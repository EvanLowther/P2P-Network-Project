"""One Connection (a thread) per neighbor, created after the handshake succeeds.

The thread runs a receive loop: read_message() -> handle() -> on_<type>().
Other threads (e.g. broadcast_have from a different connection) also call
send() on this connection, so send() must use its own lock so two messages
never interleave on the socket.

Per-connection flags (only this connection's logic uses them):
  choked_by_peer      True until we get 'unchoke'; set again on 'choke'
  sent_interested     what we last told them (None = nothing sent yet), so we
                      only send interested/not interested when it CHANGES
  choking_peer        whether WE are choking THEM (update_choking sets this)

Handler behavior (log with the matching PeerLogger method in every case):
  choke          set choked_by_peer; state.release_request(remote_id) so the
                 piece we were waiting on can be requested elsewhere
  unchoke        clear choked_by_peer; request_next()
  interested     state.set_neighbor_interested(remote_id, True)
  not interested state.set_neighbor_interested(remote_id, False)
  have           state.neighbor_got_piece; update_interest(); if unchoked,
                 request_next(); process.check_termination()
  bitfield       state.set_neighbor_bitfield(from_bytes(...)); update_interest();
                 process.check_termination()
  request        if we are choking them, ignore it; otherwise read the piece
                 from storage and send a 'piece' message
  piece          storage.write_piece; count = state.complete_piece(...);
                 log downloaded_piece; if that piece completed the file, log
                 completed_file (exactly once); process.broadcast_have(index);
                 process.reevaluate_interest(); request_next() if still
                 unchoked; process.check_termination()
"""

import threading

from peer_state import PeerState


class Connection(threading.Thread):
    def __init__(self, sock, remote_id: int, process):
        """`process` is the owning PeerProcess. Use it for my_id, state,
        storage, logger, config, broadcast_have(), reevaluate_interest(),
        check_termination() and on_connection_closed().
        """
        super().__init__(daemon=True, name=f"conn-{remote_id}")
        raise NotImplementedError  # TODO(team)

    @property
    def state(self) -> PeerState:
        raise NotImplementedError  # TODO(team)

    # ------------------------------------------------------------- sending

    def send(self, data: bytes) -> None:
        """sendall(data) under the send lock. Swallow OSError if the socket
        is already closed (the receive loop will notice and clean up)."""
        raise NotImplementedError  # TODO(team)

    def close(self) -> None:
        """Close the socket (unblocks the receive loop)."""
        raise NotImplementedError  # TODO(team)

    def update_interest(self) -> None:
        """Send 'interested' or 'not interested' if our interest changed."""
        raise NotImplementedError  # TODO(team)

    def request_next(self) -> None:
        """If unchoked by the peer, ask state.pick_request() for a piece and
        send a 'request' for it. Do nothing if it returns None."""
        raise NotImplementedError  # TODO(team)

    # ------------------------------------------------------------- receiving

    def run(self) -> None:
        """Loop: read_message(), then handle(). Stop on ConnectionError or
        OSError. Afterwards (in a finally block): state.release_request() and
        process.on_connection_closed(self)."""
        raise NotImplementedError  # TODO(team)

    def handle(self, msg_type: int, payload: bytes) -> None:
        """Dispatch to the on_* method for msg_type. Ignore unknown types."""
        raise NotImplementedError  # TODO(team)

    def on_choke(self, payload: bytes) -> None:
        raise NotImplementedError  # TODO(team)

    def on_unchoke(self, payload: bytes) -> None:
        raise NotImplementedError  # TODO(team)

    def on_interested(self, payload: bytes) -> None:
        raise NotImplementedError  # TODO(team)

    def on_not_interested(self, payload: bytes) -> None:
        raise NotImplementedError  # TODO(team)

    def on_have(self, payload: bytes) -> None:
        raise NotImplementedError  # TODO(team)

    def on_bitfield(self, payload: bytes) -> None:
        raise NotImplementedError  # TODO(team)

    def on_request(self, payload: bytes) -> None:
        raise NotImplementedError  # TODO(team)

    def on_piece(self, payload: bytes) -> None:
        raise NotImplementedError  # TODO(team)
