"""All shared state for one peer process, behind a single lock.

No sockets here, so everything can be unit tested. Connection threads call
these methods; each method takes self.lock internally, so callers never need
to lock themselves. Rule for callers: get what you need from PeerState, THEN
send on the socket. Never send while holding the lock.

State to keep:
  - our own bitfield (list[bool]) and piece count
  - one bitfield per neighbor, updated from 'bitfield' and 'have'
  - requested: set of piece indices requested from ANY neighbor and not yet
    received, so two neighbors never send us the same piece
  - pending: neighbor id -> the one piece index we are waiting on from them
  - which neighbors are interested in us (needed by update_choking later)
"""

import random


class PeerState:
    def __init__(self, num_pieces: int, has_file: bool, rng: random.Random | None = None):
        """Set our bitfield to all True if has_file, else all False.

        `rng` drives random piece selection; tests pass random.Random(seed).
        """
        raise NotImplementedError  # TODO(team)

    # ------------------------------------------------------------ our pieces

    def has_piece(self, index: int) -> bool:
        raise NotImplementedError  # TODO(team)

    def piece_count(self) -> int:
        raise NotImplementedError  # TODO(team)

    def my_bitfield(self) -> list[bool]:
        """Return a COPY of our bitfield (safe to use outside the lock)."""
        raise NotImplementedError  # TODO(team)

    def am_complete(self) -> bool:
        raise NotImplementedError  # TODO(team)

    def complete_piece(self, nid: int, index: int) -> int:
        """Record that piece `index` arrived from neighbor `nid`.

        Mark it as ours, remove it from `requested`, clear pending[nid], and
        return our new piece count. If we already had it, change nothing and
        return the current count.
        """
        raise NotImplementedError  # TODO(team)

    # ------------------------------------------------------- neighbor pieces

    def add_neighbor(self, nid: int) -> None:
        """Start tracking `nid` with an all-False bitfield.

        A neighbor with no pieces may never send a bitfield, so this default
        matters.
        """
        raise NotImplementedError  # TODO(team)

    def set_neighbor_bitfield(self, nid: int, bits: list[bool]) -> None:
        raise NotImplementedError  # TODO(team)

    def neighbor_got_piece(self, nid: int, index: int) -> None:
        """Update `nid`'s bitfield after a 'have' message."""
        raise NotImplementedError  # TODO(team)

    def neighbor_complete(self, nid: int) -> bool:
        raise NotImplementedError  # TODO(team)

    def is_interesting(self, nid: int) -> bool:
        """True if `nid` has at least one piece we do not have."""
        raise NotImplementedError  # TODO(team)

    # ---------------------------------------------------------------- requests

    def pick_request(self, nid: int) -> int | None:
        """Choose the next piece to request from `nid`, or None.

        Pick uniformly at random (using self.rng) among pieces that `nid` has,
        we do not have, and are not in `requested`. Record the choice in
        `requested` and pending[nid]. Return None if nothing qualifies OR if
        `nid` already has a pending request (only one outstanding at a time).
        """
        raise NotImplementedError  # TODO(team)

    def release_request(self, nid: int) -> int | None:
        """Forget the pending request to `nid` (we were choked, or it closed).

        Remove that index from `requested` so another neighbor can supply it.
        Return the released index, or None if nothing was pending.
        """
        raise NotImplementedError  # TODO(team)

    # ------------------------------------------------------------- interest

    def set_neighbor_interested(self, nid: int, interested: bool) -> None:
        """Record an 'interested' / 'not interested' message from `nid`."""
        raise NotImplementedError  # TODO(team)

    def interested_neighbors(self) -> list[int]:
        raise NotImplementedError  # TODO(team)

    # ----------------------------------------------------------- termination

    def everyone_complete(self, other_peer_ids: list[int]) -> bool:
        """True if we AND every peer in `other_peer_ids` have the whole file.

        A peer we have not connected to yet counts as NOT complete, so we never
        quit before late peers have joined and finished.
        """
        raise NotImplementedError  # TODO(team)
