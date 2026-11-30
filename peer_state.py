"""All shared state for one peer process, behind a lock.

No sockets here, so we can do our own unit tested. Connection threads call
these methods. Each method takes self.lock internally, so callers never need
to lock themselves. Rule for callers: get what you need from PeerState, then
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
import threading


class PeerState:
    def __init__(self, num_pieces: int, has_file: bool, rng: random.Random | None = None):
        # Save how many pieces make up the whole file.
        self.num_pieces = num_pieces

        # A lock stops two connection threads from changing our data at once.
        self.lock = threading.Lock()
        self.rng = rng if rng is not None else random.Random()

        # True means we have the piece. A peer with the full file has all True.
        self.pieces = [has_file] * num_pieces
        self.count = num_pieces if has_file else 0

        # Keep track of which pieces each neighbor has.
        self.neighbor_bits = {}

        # Remember pieces we have asked for but haven't received yet.
        self.requested = set()
        self.pending = {}

        # Remember which neighbors want pieces from us.
        self.neighbor_interest = {}
        self.downloaded = {}

    # ------------------------------------------------------------ our pieces

    def has_piece(self, index: int) -> bool:
        with self.lock:
            if index < 0 or index >= self.num_pieces:
                raise IndexError("Invalid piece index")
            return self.pieces[index]

    def piece_count(self) -> int:
        with self.lock:
            return self.count

    def my_bitfield(self) -> list[bool]:
        # Return a copy so other code can't accidentally change our list.
        with self.lock:
            return self.pieces.copy()

    def am_complete(self) -> bool:
        with self.lock:
            return self.count == self.num_pieces

    def complete_piece(self, nid: int, index: int) -> int:
        # This runs after a new piece has been downloaded from a neighbor.
        with self.lock:
            if index < 0 or index >= self.num_pieces:
                raise IndexError("Invalid piece index")

            # The request is finished, so it no longer needs to be reserved.
            old_request = self.pending.pop(nid, None)
            if old_request is not None:
                self.requested.discard(old_request)
            self.requested.discard(index)

            # Don't count the same piece twice.
            if not self.pieces[index]:
                self.pieces[index] = True
                self.count += 1

            return self.count

    # ------------------------------------------------------- neighbor pieces

    def add_neighbor(self, nid: int) -> None:
        # A new neighbor starts with no known pieces until it tells us.
        with self.lock:
            if nid not in self.neighbor_bits:
                self.neighbor_bits[nid] = [False] * self.num_pieces
                self.neighbor_interest[nid] = False

    def set_neighbor_bitfield(self, nid: int, bits: list[bool]) -> None:
        # Store the list of pieces a neighbor sent in its bitfield message.
        if len(bits) != self.num_pieces:
            raise ValueError("Neighbor bitfield has the wrong size")

        with self.lock:
            self.neighbor_bits[nid] = bits.copy()
            self.neighbor_interest.setdefault(nid, False)

    def neighbor_got_piece(self, nid: int, index: int) -> None:
        # A 'have' message tells us this neighbor now has one more piece.
        with self.lock:
            if index < 0 or index >= self.num_pieces:
                raise IndexError("Invalid piece index")
            self.neighbor_bits[nid][index] = True

    def neighbor_complete(self, nid: int) -> bool:
        with self.lock:
            if nid not in self.neighbor_bits:
                return False
            return all(self.neighbor_bits[nid])

    def is_interesting(self, nid: int) -> bool:
        # A neighbor is interesting if it has a piece that we still need.
        with self.lock:
            if nid not in self.neighbor_bits:
                return False

            for index in range(self.num_pieces):
                if self.neighbor_bits[nid][index] and not self.pieces[index]:
                    return True
            return False

    # ---------------------------------------------------------------- requests

    def pick_request(self, nid: int) -> int | None:
        # Choose a random piece that the neighbor has and we don't have.
        with self.lock:
            if nid in self.pending or nid not in self.neighbor_bits:
                return None

            choices = []
            for index in range(self.num_pieces):
                if (self.neighbor_bits[nid][index]
                        and not self.pieces[index]
                        and index not in self.requested):
                    choices.append(index)

            if not choices:
                return None

            index = self.rng.choice(choices)

            # Reserve the piece so we don't ask another neighbor for it too.
            self.requested.add(index)
            self.pending[nid] = index
            return index

    def release_request(self, nid: int) -> int | None:
        # If a neighbor chokes us or disconnects, let someone else send it.
        with self.lock:
            index = self.pending.pop(nid, None)
            if index is not None:
                self.requested.discard(index)
            return index
    def record_download(self, nid: int, nbytes: int) -> None:
        with self.lock:
            self.downloaded[nid] = self.downloaded.get(nid, 0) + nbytes
    
    def take_rates(self) -> dict[int, float]:
        with self.lock:
            rates = {nid: float(n) for nid, n in self.downloaded.items()}
            self.downloaded = {}
            return rates
    # ------------------------------------------------------------- interest

    def set_neighbor_interested(self, nid: int, interested: bool) -> None:
        with self.lock:
            self.neighbor_interest[nid] = interested

    def interested_neighbors(self) -> list[int]:
        # Return the IDs of neighbors who currently want our pieces.
        with self.lock:
            neighbors = []
            for nid, interested in self.neighbor_interest.items():
                if interested:
                    neighbors.append(nid)
            return neighbors

    # ----------------------------------------------------------- termination

    def everyone_complete(self, other_peer_ids: list[int]) -> bool:
        # We can stop only when we AND every other peer have the entire file.
        with self.lock:
            if self.count != self.num_pieces:
                return False

            for nid in other_peer_ids:
                if nid not in self.neighbor_bits:
                    return False
                if not all(self.neighbor_bits[nid]):
                    return False

            return True
