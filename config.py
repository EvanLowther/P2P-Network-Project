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
        raise NotImplementedError  # TODO(team)

    def piece_length(self, index: int) -> int:
        """Size in bytes of piece `index`.

        Every piece is piece_size bytes except possibly the last one, which holds
        whatever is left over (5,992 bytes in the example above). Raise
        IndexError for an index outside [0, num_pieces).
        """
        raise NotImplementedError  # TODO(team)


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
    raise NotImplementedError  # TODO(team)


def load_peers(path: str = "PeerInfo.cfg") -> list[PeerInfo]:
    """Read PeerInfo.cfg and return the peers IN FILE ORDER.

    Order matters: a peer dials every peer listed above it and accepts
    connections from every peer listed below it.
    """
    raise NotImplementedError  # TODO(team)
