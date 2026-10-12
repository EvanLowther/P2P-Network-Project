"""Writes log_peer_<ID>.log using the exact wording required by the spec.

Every line is "<timestamp>: <event text>". The timestamp format is ours to
choose but must include date, hour, minute and second, and must not itself
contain ": " (colon + space) so lines stay easy to parse.

Event text (A = this peer, B = the other peer):
  Peer A makes a connection to Peer B.
  Peer A is connected from Peer B.
  Peer A has the preferred neighbors id1,id2,id3.
  Peer A has the optimistically unchoked neighbor id.
  Peer A is unchoked by B.
  Peer A is choked by B.
  Peer A received the 'have' message from B for the piece i.
  Peer A received the 'interested' message from B.
  Peer A received the 'not interested' message from B.
  Peer A has downloaded the piece i from B. Now the number of pieces it has is n.
  Peer A has downloaded the complete file.

Many threads log at once, so writes must be guarded by a lock and flushed
after each line (so a crash still leaves a useful log).
"""

from datetime import datetime


class PeerLogger:
    def __init__(self, peer_id: int, path: str, clock=datetime.now):
        """Open `path` for writing (truncate any old log).

        `clock` returns a datetime; tests pass a fixed one.
        """
        raise NotImplementedError  # TODO(team)

    def _write(self, text: str) -> None:
        """Write "<timestamp>: <text>\\n" under the lock and flush."""
        raise NotImplementedError  # TODO(team)

    def close(self) -> None:
        raise NotImplementedError  # TODO(team)

    # One method per event. Each just formats the text and calls _write.

    def made_connection(self, other: int) -> None:
        raise NotImplementedError  # TODO(team)

    def connected_from(self, other: int) -> None:
        raise NotImplementedError  # TODO(team)

    def preferred_neighbors(self, ids: list[int]) -> None:
        raise NotImplementedError  # TODO(team)

    def optimistic_neighbor(self, other: int) -> None:
        raise NotImplementedError  # TODO(team)

    def unchoked_by(self, other: int) -> None:
        raise NotImplementedError  # TODO(team)

    def choked_by(self, other: int) -> None:
        raise NotImplementedError  # TODO(team)

    def received_have(self, other: int, index: int) -> None:
        raise NotImplementedError  # TODO(team)

    def received_interested(self, other: int) -> None:
        raise NotImplementedError  # TODO(team)

    def received_not_interested(self, other: int) -> None:
        raise NotImplementedError  # TODO(team)

    def downloaded_piece(self, index: int, other: int, count: int) -> None:
        raise NotImplementedError  # TODO(team)

    def completed_file(self) -> None:
        raise NotImplementedError  # TODO(team)
