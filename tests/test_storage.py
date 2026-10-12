import os

import pytest

from config import CommonConfig
from storage import PieceStorage

# 100-byte file, 32-byte pieces -> 4 pieces, the last one is 4 bytes.
CFG = CommonConfig(2, 5, 15, "TheFile.dat", 100, 32)
DATA = bytes(range(100))


def test_seed_reads_pieces(tmp_path):
    d = tmp_path / "peer_1001"
    d.mkdir()
    (d / "TheFile.dat").write_bytes(DATA)
    s = PieceStorage(str(d), CFG, has_file=True)
    try:
        assert s.read_piece(0) == DATA[0:32]
        assert s.read_piece(2) == DATA[64:96]
        assert s.read_piece(3) == DATA[96:100]
    finally:
        s.close()


def test_seed_missing_file(tmp_path):
    d = tmp_path / "peer_1001"
    d.mkdir()
    with pytest.raises(FileNotFoundError):
        PieceStorage(str(d), CFG, has_file=True)


def test_seed_wrong_size(tmp_path):
    d = tmp_path / "peer_1001"
    d.mkdir()
    (d / "TheFile.dat").write_bytes(DATA[:50])
    with pytest.raises(ValueError):
        PieceStorage(str(d), CFG, has_file=True)


def test_leecher_creates_dir_and_writes_out_of_order(tmp_path):
    d = tmp_path / "peer_1002"
    s = PieceStorage(str(d), CFG, has_file=False)
    try:
        assert os.path.getsize(s.path) == 100
        for i in [3, 1, 0, 2]:
            s.write_piece(i, DATA[i * 32:min((i + 1) * 32, 100)])
        assert s.read_piece(1) == DATA[32:64]
    finally:
        s.close()
    assert (d / "TheFile.dat").read_bytes() == DATA


def test_write_wrong_length(tmp_path):
    s = PieceStorage(str(tmp_path / "peer_1002"), CFG, has_file=False)
    try:
        with pytest.raises(ValueError):
            s.write_piece(3, b"x" * 32)  # last piece must be 4 bytes
    finally:
        s.close()
