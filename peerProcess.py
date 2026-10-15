"""Entry point: python peerProcess.py <peer ID>

Run from the working directory that holds Common.cfg and PeerInfo.cfg. All
paths (configs, peer_<ID>/, log_peer_<ID>.log) are relative to the current
directory.

Startup:
  1. Load both config files and find our own entry (exit with a message if the
     ID is not in PeerInfo.cfg).
  2. Create PieceStorage("peer_<ID>", ...), PeerLogger("log_peer_<ID>.log"),
     and PeerState.
  3. Start the listener thread on our port.
  4. Dial every peer listed ABOVE us in PeerInfo.cfg.
  5. Wait until check_termination() decides everyone is done, then shut down.

Connection setup (both directions):
  - Send our handshake, read theirs with read_handshake().
  - Dialing: the ID must equal the peer we dialed. Accepting: the ID must be a
    peer listed BELOW us that is not already connected. Close the socket
    otherwise.
  - Log made_connection (we dialed) or connected_from (we accepted).
  - start_connection(): see its docstring for the bitfield ordering rule.

Midpoint stand-in for choking: update_choking() unchokes every neighbor.
The second half replaces only that method's body (see scheduler.py).
"""

import socket
import sys
import threading
import time

from bitfield import to_bytes
from config import load_common, load_peers
from connection import Connection
from logger import PeerLogger
from messages import BITFIELD, UNCHOKE, build_handshake, encode, encode_have, read_handshake
from peer_state import PeerState
from storage import PieceStorage


class PeerProcess:
    def __init__(self, peer_id: int):
        # Read the shared settings and look up this peer's information.
        self.my_id = peer_id
        self.config = load_common()
        self.peers = load_peers()

        my_position = None
        for i, peer in enumerate(self.peers):
            if peer.peer_id == peer_id:
                my_position = i
                break

        if my_position is None:
            raise ValueError(f"Peer {peer_id} was not found in PeerInfo.cfg")

        self.me = self.peers[my_position]
        self.earlier = self.peers[:my_position]
        self.later = self.peers[my_position + 1:]
        self.other_ids = [peer.peer_id for peer in self.peers if peer.peer_id != peer_id]

        # Store the pieces in this peer's folder, and keep track of its state.
        self.storage = PieceStorage(f"peer_{peer_id}", self.config, self.me.has_file)
        self.logger = PeerLogger(peer_id, f"log_peer_{peer_id}.log")
        self.state = PeerState(self.config.num_pieces, self.me.has_file)

        # Each peer has one connection to every other peer.
        self.connections = {}
        self.conn_lock = threading.Lock()
        self.done = threading.Event()

        self.server_socket = None
        self.listener_thread = None
        self.listener_ready = threading.Event()
        self.listener_error = None
        self.shutdown_lock = threading.Lock()
        self.closed = False

    def run(self) -> None:
        # Listen first so later peers can connect to us.
        try:
            self.listener_thread = threading.Thread(target=self.listen_loop, daemon=True)
            self.listener_thread.start()
            self.listener_ready.wait()

            if self.listener_error is not None:
                raise self.listener_error

            # Connect to every peer that comes before us in PeerInfo.cfg.
            self.dial_earlier_peers()
            self.check_termination()

            # Wait until every peer has finished downloading.
            self.done.wait()
        finally:
            self.shutdown()

    # Connection - DO this section, the functions above, and main.

    def listen_loop(self) -> None:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
                server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                server.bind(("", self.me.port))
                server.listen()
                server.settimeout(0.5)
                self.server_socket = server
                self.listener_ready.set()

                while not self.done.is_set():
                    try:
                        client, _address = server.accept()
                    except socket.timeout:
                        continue
                    except OSError:
                        break

                    # Handle each incoming handshake in its own thread.
                    threading.Thread(
                        target=self.handle_incoming, args=(client,), daemon=True
                    ).start()
        except OSError as error:
            if not self.done.is_set():
                self.listener_error = error
                self.done.set()
        finally:
            self.listener_ready.set()

    def handle_incoming(self, sock) -> None:
        connected = False
        try:
            sock.settimeout(10)
            sock.sendall(build_handshake(self.my_id))
            remote_id = read_handshake(sock)

            # Only peers listed below us are allowed to connect to us.
            allowed_ids = [peer.peer_id for peer in self.later]
            if remote_id not in allowed_ids:
                return

            with self.conn_lock:
                if remote_id in self.connections:
                    return

            sock.settimeout(None)
            self.start_connection(sock, remote_id)
            connected = True
            self.logger.connected_from(remote_id)
        except (OSError, ValueError, ConnectionError):
            pass
        finally:
            if not connected:
                sock.close()

    def dial_earlier_peers(self) -> None:
        for peer in self.earlier:
            last_error = None

            # An earlier peer might need a few seconds to start listening.
            for attempt in range(30):
                if self.done.is_set():
                    return

                try:
                    sock = socket.create_connection((peer.host, peer.port), timeout=3)
                except OSError as error:
                    last_error = error
                    time.sleep(1)
                    continue

                connected = False
                try:
                    sock.sendall(build_handshake(self.my_id))
                    remote_id = read_handshake(sock)
                    if remote_id != peer.peer_id:
                        raise ValueError(f"Expected peer {peer.peer_id}, got {remote_id}")

                    sock.settimeout(None)
                    self.start_connection(sock, remote_id)
                    connected = True
                    self.logger.made_connection(remote_id)
                finally:
                    if not connected:
                        sock.close()
                break
            else:
                raise ConnectionError(
                    f"Could not connect to peer {peer.peer_id}: {last_error}"
                )

    def start_connection(self, sock, remote_id: int) -> None:
        # Send our bitfield before any other normal messages on this socket.
        with self.conn_lock:
            self.state.add_neighbor(remote_id)
            conn = Connection(sock, remote_id, self)
            bits = self.state.my_bitfield()
            if any(bits):
                conn.send(encode(BITFIELD, to_bytes(bits)))
            self.connections[remote_id] = conn

        conn.start()
        self.update_choking()

    def on_connection_closed(self, conn: Connection) -> None:
        # Only remove the connection if it is still the current one.
        with self.conn_lock:
            if self.connections.get(conn.remote_id) is conn:
                del self.connections[conn.remote_id]
        self.state.release_request(conn.remote_id)

    # Basic protocol functions for the midpoint.
    # The full choking and unchoking logic will be added later.

    def update_choking(self) -> None:
        # For now, allow every connected neighbor to request pieces.
        # Later, the scheduler will decide who gets unchoked.
        with self.conn_lock:
            connections = list(self.connections.values())

        for conn in connections:
            if getattr(conn, "choking_peer", True):
                conn.send(encode(UNCHOKE))
                conn.choking_peer = False

    def broadcast_have(self, index: int) -> None:
        # Tell all connected peers that we now have this piece.
        with self.conn_lock:
            connections = list(self.connections.values())

        for conn in connections:
            conn.send(encode_have(index))

    def reevaluate_interest(self) -> None:
        # Check if each neighbor still has pieces we need.
        with self.conn_lock:
            connections = list(self.connections.values())

        for conn in connections:
            conn.update_interest()

    def check_termination(self) -> None:
        # Stop the program when we and every other peer have the full file.
        if self.state.everyone_complete(self.other_ids):
            self.done.set()

    def shutdown(self) -> None:
        # Make sure shutdown only happens once.
        with self.shutdown_lock:
            if self.closed:
                return
            self.closed = True

        # Tell our threads that the program is stopping.
        self.done.set()

        # Stop accepting new connections.
        if self.server_socket is not None:
            self.server_socket.close()

        # Make a copy of the connections before closing them.
        with self.conn_lock:
            connections = list(self.connections.values())

        for conn in connections:
            conn.close()

        # Give the connection threads time to finish.
        for conn in connections:
            if conn.is_alive() and conn is not threading.current_thread():
                conn.join(timeout=1)

        # Close the file and log after the connections stop.
        self.storage.close()
        self.logger.close()
    #------------------------------------------------------------------------------
def main(argv: list[str]) -> int:
    # Check that the user entered a peer ID.
    if len(argv) != 2:
        print("Usage: python peerProcess.py <peer_id>")
        return 1

    # Convert the given peer ID into an integer.
    try:
        peer_id = int(argv[1])
    except ValueError:
        print("Error: Peer ID must be a number.")
        return 1

    # Create the peer and start the program.
    try:
        peer = PeerProcess(peer_id)
        peer.run()
    except KeyboardInterrupt:
        print("Peer process stopped.")
    except (OSError, ValueError) as error:
        print(f"Error: {error}")
        return 1

    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv))
