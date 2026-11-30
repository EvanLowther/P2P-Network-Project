"""Parsing for Common.cfg and PeerInfo.cfg.

  Common.cfg has one "Key Value" pair per line:
    NumberOfPreferredNeighbors, UnchokingInterval, OptimisticUnchokingInterval, fileName, FileSize, PieceSize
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
        #Function returns the total number of pieces that our file is split into
        #file_size / piece_size rounded up
        #Example: 100,000,232 / 32,768 = 305.18 so round to 306
        result = self.file_size // self.piece_size
        if self.file_size % self.piece_size != 0:
            result += 1
        return result
        

    def piece_length(self, index: int) -> int:
        #Get the piece length of eahc byte. Each piece is piece_size except maybe the last one
        if index < 0 or index >= self.num_pieces:
            raise IndexError ##Error is index is outside of [0, num_pieces)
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
    #Parse Common.cfg and return CommonConfig
    values = {}
    with open(path, "r") as file:
        for line in file:
            parts = line.split()
            if not parts:
                continue
            if len(parts) != 2:
                raise ValueError(f"Common.cfg bad line error: {line.strip()}!r")
            key, value = parts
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
            raise ValueError(f"Common.cfg is missing {key}") #Error since key is missing
    
    return CommonConfig(
        num_preferred=int(values["NumberOfPreferredNeighbors"]),
        unchoke_interval=int(values["UnchokingInterval"]),
        optimistic_interval=int(values["OptimisticUnchokingInterval"]),
        file_name=values["FileName"],
        file_size=int(values["FileSize"]),
        piece_size=int(values["PieceSize"])
    )



def load_peers(path: str = "PeerInfo.cfg") -> list[PeerInfo]:
    #Read PeerInfo.cfg and then returns the peers in file order

    peers = []
    with open(path, "r") as file:
        for line in file:
            parts = line.split()
            #Ensure that all 4 pieces data in the file is actually in it
            if not parts:
                continue
            if len(parts) != 4:
                raise ValueError(f"PeerInfo.cfg has bad line: {line.strip()!r}")

            peer_id, host, port, has_file = parts
            
            peers.append(PeerInfo(
                peer_id = int(peer_id),
                host = host,
                port = int(port),
                has_file = (has_file == "1")
            ))
    return peers 
