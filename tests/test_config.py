import pytest

from config import CommonConfig, PeerInfo, load_common, load_peers

SPEC_COMMON = """NumberOfPreferredNeighbors 2
UnchokingInterval 5
OptimisticUnchokingInterval 15
FileName TheFile.dat
FileSize 10000232
PieceSize 32768
"""

SPEC_PEERS = """1001 lin114-00.cise.ufl.edu 6008 1
1002 lin114-01.cise.ufl.edu 6008 0

1003 localhost 6010 0
"""


def make_common(file_size, piece_size):
    return CommonConfig(2, 5, 15, "TheFile.dat", file_size, piece_size)


def test_load_common(tmp_path):
    p = tmp_path / "Common.cfg"
    p.write_text(SPEC_COMMON)
    c = load_common(str(p))
    assert c == CommonConfig(2, 5, 15, "TheFile.dat", 10000232, 32768)


def test_load_common_missing_key(tmp_path):
    p = tmp_path / "Common.cfg"
    p.write_text("NumberOfPreferredNeighbors 2\n")
    with pytest.raises(ValueError):
        load_common(str(p))


def test_load_peers_keeps_order_and_types(tmp_path):
    p = tmp_path / "PeerInfo.cfg"
    p.write_text(SPEC_PEERS)
    peers = load_peers(str(p))
    assert peers == [
        PeerInfo(1001, "lin114-00.cise.ufl.edu", 6008, True),
        PeerInfo(1002, "lin114-01.cise.ufl.edu", 6008, False),
        PeerInfo(1003, "localhost", 6010, False),
    ]


# Byte-for-byte shape of the official small sample's PeerInfo.cfg: Windows
# line endings, trailing spaces, and no newline after the last line.
SAMPLE_PEERS = (
    "1001 lin114-00.cise.ufl.edu 6001 1 \r\n"
    "1002 lin114-01.cise.ufl.edu 6001 0 \r\n"
    "1005 lin114-04.cise.ufl.edu 6001 0 \r\n"
    "1006 lin114-05.cise.ufl.edu 6001 1\r\n"
    "1009 lin114-08.cise.ufl.edu 6001 0 "
)


def test_load_peers_sample_format(tmp_path):
    p = tmp_path / "PeerInfo.cfg"
    p.write_bytes(SAMPLE_PEERS.encode())
    peers = load_peers(str(p))
    assert [x.peer_id for x in peers] == [1001, 1002, 1005, 1006, 1009]
    assert [x.has_file for x in peers] == [True, False, False, True, False]
    assert all(x.host.endswith(".cise.ufl.edu") and x.port == 6001 for x in peers)


def test_load_common_sample_format(tmp_path):
    # The sample Common.cfg has no newline after the last line.
    p = tmp_path / "Common.cfg"
    p.write_text("NumberOfPreferredNeighbors 3\nUnchokingInterval 5\n"
                 "OptimisticUnchokingInterval 10\nFileName thefile\n"
                 "FileSize 2167705\nPieceSize 16384")
    assert load_common(str(p)) == CommonConfig(3, 5, 10, "thefile", 2167705, 16384)


@pytest.mark.parametrize("file_size, pieces, last", [
    (2167705, 133, 5017),     # project_config_file_small (thefile)
    (24301474, 1484, 4002),   # project_config_file_large (tree.jpg)
])
def test_sample_piece_math(file_size, pieces, last):
    c = make_common(file_size, 16384)
    assert c.num_pieces == pieces
    assert c.piece_length(pieces - 1) == last


def test_spec_piece_math():
    c = make_common(10000232, 32768)
    assert c.num_pieces == 306
    assert c.piece_length(0) == 32768
    assert c.piece_length(304) == 32768
    assert c.piece_length(305) == 5992


def test_exact_multiple_has_no_short_piece():
    c = make_common(32768 * 4, 32768)
    assert c.num_pieces == 4
    assert c.piece_length(3) == 32768


def test_file_smaller_than_one_piece():
    c = make_common(1000, 32768)
    assert c.num_pieces == 1
    assert c.piece_length(0) == 1000


def test_demo_config():
    # Demo uses a >= 20 MB file with 16384-byte pieces.
    c = make_common(20 * 1024 * 1024 + 7, 16384)
    assert c.num_pieces == 1281
    assert c.piece_length(1280) == 7


def test_piece_length_out_of_range():
    c = make_common(10000232, 32768)
    with pytest.raises(IndexError):
        c.piece_length(306)
    with pytest.raises(IndexError):
        c.piece_length(-1)
