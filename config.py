"""Parsing for Common.cfg and PeerInfo.cfg.

Spec:
  Common.cfg has one "Key Value" pair per line:
      NumberOfPreferredNeighbors, UnchokingInterval, OptimisticUnchokingInterval,
      FileName, FileSize, PieceSize
  PeerInfo.cfg has one peer per line: "<peer id> <host> <port> <has file 1/0>".
  Blank lines and surrounding whitespace should be ignored in both files.
"""

from dataclasses import dataclass


@dataclass
class CommonConfig:
    num_preferred: int        # NumberOfPreferredNeighbors (k)
    unchoke_interval: int     # UnchokingInterval in seconds (p)
    optimistic_interval: int  # OptimisticUnchokingInterval in seconds (m)
    file_name: str
    file_size: int            # bytes
    piece_size: int           # bytes

    @property
    def num_pieces(self) -> int:
        """Total number of pieces: file_size / piece_size rounded UP.

        Example: 10,000,232 / 32,768 -> 306 pieces.
        """
        result = self.file_size // self.piece_size
        if self.file_size % self.piece_size != 0:
            result += 1
        return result
        

    def piece_length(self, index: int) -> int:
        """Size in bytes of piece `index`.

        Every piece is piece_size bytes except possibly the last one, which holds
        whatever is left over (5,992 bytes in the example above). Raise
        IndexError for an index outside [0, num_pieces).
        """
        if index < 0 or index >= self.num_pieces:
            raise IndexError
        startByte = index * self.piece_size 
        leftover = self.file_size - startByte
        return min(leftover, self.piece_size)



@dataclass
class PeerInfo:
    peer_id: int
    host: str
    port: int
    has_file: bool


def load_common(path: str = "Common.cfg") -> CommonConfig:
    """Read Common.cfg and return a CommonConfig.

    Raise ValueError if a required key is missing.
    """
    values = {}
    with open(path, "r") as file:
        for line in file:
            key, value = line.split()
            values[key] = value
    required = [
        "NumberOfPreferredNeighbors",
        "UnchokingInterval",
        "OptimisticUnchokingInterval",
        "FileName",
        "FileSize",
        "PieceSize"
    ]

    for key in required:
        if key not in values:
            raise ValueError(f"Common.cfg is missing {key}")
    
    return CommonConfig(
        num_preferred=int(values["NumberOfPreferredNeighbors"]),
        unchoke_interval=int(values["UnchokingInterval"]),
        optimistic_interval=int(values["OptimisticUnchokingInterval"]),
        file_name=values["FileName"],
        file_size=int(values["FileSize"]),
        piece_size=int(values["PieceSize"])
    )



def load_peers(path: str = "PeerInfo.cfg") -> list[PeerInfo]:
    """Read PeerInfo.cfg and return the peers IN FILE ORDER.

    Order matters: a peer dials every peer listed above it and accepts
    connections from every peer listed below it.
    """
    peers = []
    with open(path, "r") as file:
        for line in file:
            parts = line.split()

            if not parts:
                continue

            peer_id, host, port, has_file = parts
            
            peers.append(PeerInfo(
                peer_id = int(peer_id),
                host = host,
                port = int(port),
                has_file = (has_file == "1")
            ))
    return peers 
