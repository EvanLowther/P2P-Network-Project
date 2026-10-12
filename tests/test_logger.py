from datetime import datetime

import pytest

from logger import PeerLogger

FIXED = datetime(2026, 10, 12, 16, 13, 5)


@pytest.fixture
def log(tmp_path):
    path = tmp_path / "log_peer_1001.log"
    lg = PeerLogger(1001, str(path), clock=lambda: FIXED)
    yield lg, path
    lg.close()


def last_line(path):
    return path.read_text().splitlines()[-1]


def check(path, expected):
    line = last_line(path)
    timestamp, sep, text = line.partition(": ")
    assert sep, f"missing ': ' separator in {line!r}"
    assert text == expected
    # Timestamp must carry date + hour/minute/second.
    assert "2026" in timestamp and "16" in timestamp and "13" in timestamp and "05" in timestamp


@pytest.mark.parametrize("call, expected", [
    (lambda lg: lg.made_connection(1002), "Peer 1001 makes a connection to Peer 1002."),
    (lambda lg: lg.connected_from(1003), "Peer 1001 is connected from Peer 1003."),
    (lambda lg: lg.preferred_neighbors([1002, 1003, 1005]),
     "Peer 1001 has the preferred neighbors 1002,1003,1005."),
    (lambda lg: lg.optimistic_neighbor(1004), "Peer 1001 has the optimistically unchoked neighbor 1004."),
    (lambda lg: lg.unchoked_by(1002), "Peer 1001 is unchoked by 1002."),
    (lambda lg: lg.choked_by(1002), "Peer 1001 is choked by 1002."),
    (lambda lg: lg.received_have(1002, 17), "Peer 1001 received the 'have' message from 1002 for the piece 17."),
    (lambda lg: lg.received_interested(1002), "Peer 1001 received the 'interested' message from 1002."),
    (lambda lg: lg.received_not_interested(1002), "Peer 1001 received the 'not interested' message from 1002."),
    (lambda lg: lg.downloaded_piece(5, 1002, 42),
     "Peer 1001 has downloaded the piece 5 from 1002. Now the number of pieces it has is 42."),
    (lambda lg: lg.completed_file(), "Peer 1001 has downloaded the complete file."),
])
def test_exact_wording(log, call, expected):
    lg, path = log
    call(lg)
    check(path, expected)


def test_lines_are_flushed_and_appended(log):
    lg, path = log
    lg.made_connection(1002)
    lg.made_connection(1003)
    # Read while the logger is still open: lines must already be on disk.
    assert len(path.read_text().splitlines()) == 2
