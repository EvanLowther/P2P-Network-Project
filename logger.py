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
import threading

class PeerLogger:

    # Given this peer's ID (int), the log file path (str), and a clock function
    # -> Opens the log file for writing (erases any old log)
    # -> Saves the peer ID and clock, and makes a lock for threads
    # -> Returns nothing

    def __init__(self, peer_id: int, path: str, clock=datetime.now):
        self.peer_id, self.clock, self.thread_lock, self.log_File = peer_id, clock, threading.Lock(),open(path, "w")
    




    # Given the event text (str), like "Peer 1001 is choked by 1002."
    # -> Writes one line to the file: "<timestamp>: <text>" plus a newline
    # -> Holds the lock while writing, then flushes so the line hits the disk
    # -> Returns nothing

    def _write(self, text: str) -> None:
        timestamp = self.clock().strftime("%Y-%m-%d %H:%M:%S")
        with self.thread_lock:
            self.log_File.write(f"{timestamp}: {text}\n")
            self.log_File.flush()
    
    # Given nothing
    # -> Closes the log file
    # -> Returns nothing
    def close(self) -> None:
        self.log_File.close()


    # ---------------------------------------------------- one method per event
    # Each one builds its sentence and passes it to _write. All return nothing.

    # Given the other peer's ID (int)
    # -> Writes "Peer 1001 makes a connection to Peer 1002."

    def made_connection(self, other: int) -> None:
        self._write(f"Peer {self.peer_id} makes a connection to Peer {other}.")
        


    # Given the other peer's ID (int)
    # -> Writes "Peer 1001 is connected from Peer 1003."

    def connected_from(self, other: int) -> None:
        self._write(f"Peer {self.peer_id} is connected from Peer {other}.")


    # Given a list of neighbor IDs (list of int)
    # -> Writes "Peer 1001 has the preferred neighbors 1002,1003,1005."
    #    (commas, no spaces)

    def preferred_neighbors(self, ids: list[int]) -> None:
        neighborList = ",".join(str(n) for n in ids)
        self._write(f"Peer {self.peer_id} has the preferred neighbors {neighborList}.")


    # Given the neighbor's ID (int)
    # -> Writes "Peer 1001 has the optimistically unchoked neighbor 1004."

    def optimistic_neighbor(self, other: int) -> None:
        self._write(f"Peer {self.peer_id} has the optimistically unchoked neighbor {other}.")

    # Given the ID of the peer that unchoked us (int)
    # -> Writes "Peer 1001 is unchoked by 1002."

    def unchoked_by(self, other: int) -> None:
        self._write(f"Peer {self.peer_id} is unchoked by {other}.")


    # Given the ID of the peer that choked us (int)
    # -> Writes "Peer 1001 is choked by 1002."

    def choked_by(self, other: int) -> None:
        self._write(f"Peer {self.peer_id} is choked by {other}.")


    # Given the sender's ID (int) and the piece index (int)
    # -> Writes "Peer 1001 received the 'have' message from 1002 for the piece 17."

    def received_have(self, other: int, index: int) -> None:
        self._write(f"Peer {self.peer_id} received the 'have' message from {other} for the piece {index}.")


    # Given the sender's ID (int)
    # -> Writes "Peer 1001 received the 'interested' message from 1002."

    def received_interested(self, other: int) -> None:
        self._write(f"Peer {self.peer_id} received the 'interested' message from {other}.")


    # Given the sender's ID (int)
    # -> Writes "Peer 1001 received the 'not interested' message from 1002."

    def received_not_interested(self, other: int) -> None:
        self._write(f"Peer {self.peer_id} received the 'not interested' message from {other}.")


    # Given the piece index (int), the sender's ID (int), and our new piece count (int)
    # -> Writes "Peer 1001 has downloaded the piece 5 from 1002.
    #    Now the number of pieces it has is 42." (all on one line)

    def downloaded_piece(self, index: int, other: int, count: int) -> None:
        self._write(f"Peer {self.peer_id} has downloaded the piece {index} from {other}. Now the number of pieces it has is {count}.")

    # Given nothing
    # -> Writes "Peer 1001 has downloaded the complete file."

    def completed_file(self) -> None:
        self._write(f"Peer {self.peer_id} has downloaded the complete file.")