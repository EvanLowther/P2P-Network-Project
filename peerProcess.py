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

import sys
import threading

from connection import Connection


class PeerProcess:
    def __init__(self, peer_id: int):
        """Load configs and build storage, logger and state. Do NOT open
        sockets here (keeps construction cheap and testable).

        Useful attributes: my_id, config, peers (file order), me, earlier
        (peers above us), later (peers below us), other_ids, state, storage,
        logger, connections (dict id -> Connection), conn_lock, done
        (threading.Event).
        """
        raise NotImplementedError  # TODO(team)

    def run(self) -> None:
        """Start listener, dial earlier peers, wait on self.done, shutdown()."""
        raise NotImplementedError  # TODO(team)

    # Connection - DO this section, the functions above, and main.

    def listen_loop(self) -> None:
        """Bind to our port (set SO_REUSEADDR), listen, and accept() until
        shutdown. Hand each accepted socket to handle_incoming()."""
        raise NotImplementedError  # TODO(team)

    def handle_incoming(self, sock) -> None:
        """Handshake with an accepted socket, validate, log, start_connection."""
        raise NotImplementedError  # TODO(team)

    def dial_earlier_peers(self) -> None:
        """Connect to each earlier peer. Retry a refused connection (e.g. once
        per second for ~30 s) since a peer may still be starting. Handshake,
        validate the ID, log, start_connection."""
        raise NotImplementedError  # TODO(team)

    def start_connection(self, sock, remote_id: int) -> None:
        """Turn a handshaken socket into a running Connection.

        Ordering matters. While holding self.conn_lock: add the neighbor to
        state, create the Connection, send our bitfield (skip it if we have
        no pieces), and add it to self.connections. Holding the lock means
        broadcast_have() can neither send a 'have' BEFORE the bitfield nor
        miss this neighbor. Then, outside the lock, start the thread and
        call update_choking().
        """
        raise NotImplementedError  # TODO(team)

    def on_connection_closed(self, conn: Connection) -> None:
        """Remove `conn` from self.connections."""
        raise NotImplementedError  # TODO(team)

    #protocol - Lets wait to complete this section ---------------------------------

    def update_choking(self) -> None:
        """MIDPOINT STAND-IN: send 'unchoke' to every neighbor we are still
        choking, and mark it unchoked. Replaced in the second half."""
        raise NotImplementedError  # TODO(team)

    def broadcast_have(self, index: int) -> None:
        """Send 'have' for `index` to every neighbor. Copy the connection list
        under conn_lock, then send outside it."""
        raise NotImplementedError  # TODO(team)

    def reevaluate_interest(self) -> None:
        """Call update_interest() on every connection (after we gain a piece,
        some neighbors may no longer be interesting)."""
        raise NotImplementedError  # TODO(team)

    def check_termination(self) -> None:
        """If state.everyone_complete(other_ids), set self.done."""
        raise NotImplementedError  # TODO(team)

    def shutdown(self) -> None:
        """Close the listening socket and every connection, then close storage
        and the logger."""
        raise NotImplementedError  # TODO(team)
    #------------------------------------------------------------------------------
def main(argv: list[str]) -> int:
    """Parse the peer ID from argv, run the peer, return an exit code.
    Print a usage message and return 1 if the argument is missing or not an int."""
    raise NotImplementedError  # TODO(team)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
