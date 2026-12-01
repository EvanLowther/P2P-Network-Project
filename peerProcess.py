"""Entry point: python peerProcess.py <peer ID>

Run from the working directory that holds Common.cfg and PeerInfo.cfg. All
paths (configs, peer_<ID>/, log_peer_<ID>.log) are relative to the current
directory.

Startup:
  1. Load both config files (exit with a message if the ID is not in PeerInfo.cfg).
  2. Create PieceStorage("peer_<ID>", ...), PeerLogger("log_peer_<ID>.log"), and PeerState.
  3. Start the listener thread on our port.
  4. Dial every peer listed ABOVE us in PeerInfo.cfg.
  5. Wait until check_termination() decides everyone is done, then shut down.

Connection setup (both directions):
  - Send our handshake, read theirs with read_handshake().
  - Dialing: the ID must equal the peer we dialed. Accepting: the ID must be a
    peer listed BELOW us that is not already connected. Close the socket otherwise.
  - Log made_connection (we dialed) or connected_from (we accepted).
  - start_connection(): see its docstring for the bitfield ordering rule.

"""

import socket
import sys
import threading
import time
import random
import traceback

from bitfield import to_bytes
from config import load_common, load_peers
from connection import Connection
from logger import PeerLogger
from messages import BITFIELD, CHOKE, UNCHOKE, build_handshake, encode, encode_have, read_handshake
from peer_state import PeerState
from scheduler import select_optimistic, select_preferred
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
        self.download_lock = threading.Lock()
        self.timer_threads = []
        self.handshake_threads = []
        self.handshake_sockets = set()
        self.connection_threads = []
        self.completed_logged = False
        self.rng = random.Random()
        self.choke_lock = threading.Lock()
        self.preferred_ids = set()
        self.optimistic_id = None

    def run(self) -> None:
        # Listen first so later peers can connect to us.
        try:
            self.listener_thread = threading.Thread(target=self.listen_loop, daemon=True)
            self.listener_thread.start()
            self.listener_ready.wait()

            if self.listener_error is not None:
                raise self.listener_error
            self.start_timers()

            # Connect to every peer that comes before us in PeerInfo.cfg.
            self.dial_earlier_peers()
            self.check_termination()

            # Wait until every peer has finished downloading.
            self.done.wait()
            if self.listener_error is not None:
                raise self.listener_error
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
                        if self.done.is_set():
                            break
                        raise

                    with self.conn_lock:
                        if self.done.is_set():
                            client.close()
                            break

                        self.handshake_sockets.add(client)

                        worker = threading.Thread(
                            target=self.handle_incoming,
                            args=(client,),
                            daemon=True
                        )

                        self.handshake_threads.append(worker)
                        worker.start()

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

            allowed_ids = [
                peer.peer_id for peer in self.later
            ]

            if remote_id not in allowed_ids:
                return

            sock.settimeout(None)

            connected = self.start_connection(
                sock, remote_id, incoming=True
            )

        except (OSError, ValueError, ConnectionError):
            pass

        finally:
            with self.conn_lock:
                self.handshake_sockets.discard(sock)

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
                    connected = self.start_connection(sock, remote_id)
                finally:
                    if not connected:
                        sock.close()
                break
            else:
                raise ConnectionError(
                    f"Could not connect to peer {peer.peer_id}: {last_error}"
                )

    def start_connection(
        self, sock, remote_id: int, incoming=False
    ) -> bool:

        with self.conn_lock:

            if self.done.is_set() or remote_id in self.connections:
                return False

            self.state.add_neighbor(remote_id)
            conn = Connection(sock, remote_id, self)

            bits = self.state.my_bitfield()

            if any(bits):
                conn.send(encode(BITFIELD, to_bytes(bits)))

            if incoming:
                self.logger.connected_from(remote_id)
            else:
                self.logger.made_connection(remote_id)

            self.connections[remote_id] = conn
            self.connection_threads.append(conn)
            self.handshake_sockets.discard(sock)

            conn.start()

            return True

    def request_from_unchoked(self) -> None:
        if self.done.is_set():
            return
        with self.conn_lock:
            connections = list(self.connections.values())
        for conn in connections:
            conn.request_next()

    def on_connection_closed(self, conn: Connection) -> None:
        with self.conn_lock:
            if self.connections.get(conn.remote_id) is conn:
                del self.connections[conn.remote_id]

        self.request_from_unchoked()

    def start_timers(self) -> None:
        for target in (self.preferred_loop, self.optimistic_loop):

            worker = threading.Thread(
                target=target,
                daemon=True
            )

            self.timer_threads.append(worker)
            worker.start()
    
    def preferred_loop(self) -> None:
        while not self.done.wait(self.config.unchoke_interval):
            try:
                self.update_preferred()
            except Exception:
                traceback.print_exc()
    
    def optimistic_loop(self) -> None:
        while not self.done.wait(self.config.optimistic_interval):
            try:
                self.update_optimistic()
            except Exception:
                traceback.print_exc()
    
    def set_choked(self, conn: Connection, choke: bool) -> None:
        with conn.upload_lock:

            if choke and not conn.choking_peer:
                conn.choking_peer = True
                conn.send(encode(CHOKE))

            elif not choke and conn.choking_peer:
                conn.choking_peer = False
                conn.send(encode(UNCHOKE))

    def update_preferred(self) -> None:
        with self.choke_lock:
            rates = self.state.take_rates()

            with self.conn_lock:
                connections = dict(self.connections)

            interested = [
                nid for nid in self.state.interested_neighbors()
                if nid in connections
            ]

            preferred = select_preferred(
                interested,
                rates,
                self.config.num_preferred,
                self.state.am_complete(),
                self.rng
            )

            if set(preferred) != self.preferred_ids:
                self.logger.preferred_neighbors(preferred)

            self.preferred_ids = set(preferred)

            keep_unchoked = set(preferred)

            if self.optimistic_id is not None:
                keep_unchoked.add(self.optimistic_id)

            # Choke the old neighbors first.
            for nid, conn in connections.items():
                if nid not in keep_unchoked:
                    self.set_choked(conn, True)

            # Then unchoke the newly selected neighbors.
            for nid, conn in connections.items():
                if nid in keep_unchoked:
                    self.set_choked(conn, False)

    def update_optimistic(self) -> None:
        with self.choke_lock:

            with self.conn_lock:
                connections = dict(self.connections)

            interested = set(self.state.interested_neighbors())

            candidates = [
                nid for nid, conn in connections.items()
                if conn.choking_peer and nid in interested
            ]

            choice = select_optimistic(candidates, self.rng)

            if choice is None:
                return

            old = self.optimistic_id

            if (
                old is not None
                and old != choice
                and old not in self.preferred_ids
                and old in connections
            ):
                self.set_choked(connections[old], True)

            self.optimistic_id = choice

            self.set_choked(connections[choice], False)
            self.logger.optimistic_neighbor(choice)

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
        with self.download_lock:
            if self.state.everyone_complete(self.other_ids):
                self.done.set()

    def shutdown(self) -> None:
        with self.shutdown_lock:
            if self.closed:
                return

            self.closed = True

        self.done.set()

        # Stop accepting connections.
        if self.server_socket is not None:
            self.server_socket.close()

        if self.listener_thread is not None:
            self.listener_thread.join()

        # Get unfinished handshakes and all connection threads.
        with self.conn_lock:
            pending = list(self.handshake_sockets)
            connections = list(self.connection_threads)

        # Close sockets that are still performing handshakes.
        for sock in pending:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

            sock.close()

        for worker in self.handshake_threads:
            worker.join()

        # Give the timer threads time to stop.
        for worker in self.timer_threads:
            worker.join(timeout=1)

        # Finish sending queued TCP messages.
        for conn in connections:
            try:
                conn.sock.shutdown(socket.SHUT_WR)
            except OSError:
                pass

        deadline = time.monotonic() + 2

        for conn in connections:
            conn.join(
                timeout=max(0, deadline - time.monotonic())
            )

        # Close the connections and wait for their threads.
        for conn in connections:
            conn.close()

        for conn in connections:
            conn.join()

        for worker in self.timer_threads:
            worker.join()

        # Close storage and logging last.
        self.storage.close()
        self.logger.close()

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
