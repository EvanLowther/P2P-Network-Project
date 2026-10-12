"""Piece storage inside peer_<ID>/.

Design: one file, peer_<ID>/<FileName>.
  - Seed (has_file=True): the file already exists; it must be exactly
    file_size bytes (raise ValueError otherwise, or FileNotFoundError if missing).
  - Leecher (has_file=False): create/overwrite the file and preallocate it to
    file_size bytes (e.g. f.truncate(file_size)), then write each piece at its
    offset (index * piece_size) as it arrives. When every piece is written the
    file is complete, so there is no separate assembly step.

Several connection threads read and write at the same time, so guard the
file handle with a lock (seek + read/write must happen together).
"""

from config import CommonConfig


class PieceStorage:
    def __init__(self, peer_dir: str, config: CommonConfig, has_file: bool):
        """Open (seed) or create and preallocate (leecher) the data file.

        Create `peer_dir` if it does not exist.
        """
        raise NotImplementedError  # TODO(team)

    @property
    def path(self) -> str:
        """Full path of the data file."""
        raise NotImplementedError  # TODO(team)

    def read_piece(self, index: int) -> bytes:
        """Return the bytes of piece `index` (config.piece_length(index) long)."""
        raise NotImplementedError  # TODO(team)

    def write_piece(self, index: int, data: bytes) -> None:
        """Write piece `index` at its offset.

        Raise ValueError if len(data) != config.piece_length(index).
        """
        raise NotImplementedError  # TODO(team)

    def close(self) -> None:
        """Flush and close the file."""
        raise NotImplementedError  # TODO(team)
