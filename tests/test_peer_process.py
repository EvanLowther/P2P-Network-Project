
import threading
import random
import peerProcess

from unittest.mock import Mock
from types import SimpleNamespace
from peer_state import PeerState
from messages import CHOKE, UNCHOKE, encode


def test_main_missing_peer_id():
    # The program should return an error if no peer ID is given.
    result = peerProcess.main(["peerProcess.py"])
    assert result == 1


def test_main_invalid_peer_id():
    # Peer IDs must be numbers, not words.
    result = peerProcess.main(["peerProcess.py", "abc"])
    assert result == 1


def test_main_valid_peer_id(monkeypatch):
    # Use a fake peer so we can test main without opening sockets.
    started = []

    class FakePeer:
        def __init__(self, peer_id):
            self.peer_id = peer_id

        def run(self):
            started.append(self.peer_id)

    monkeypatch.setattr(peerProcess, "PeerProcess", FakePeer)

    result = peerProcess.main(["peerProcess.py", "1001"])

    assert result == 0
    assert started == [1001]


def test_check_termination():
    # Check that the program stops when all peers are complete.
    peer = peerProcess.PeerProcess.__new__(
        peerProcess.PeerProcess
    )

    peer.done = threading.Event()
    peer.download_lock = threading.Lock()
    peer.other_ids = [1002]

    class FakeState:
        def everyone_complete(self, ids):
            return ids == [1002]

    peer.state = FakeState()

    peer.check_termination()

    assert peer.done.is_set()


def scheduling_peer():
    peer = peerProcess.PeerProcess.__new__(
        peerProcess.PeerProcess
    )

    peer.choke_lock = threading.Lock()
    peer.conn_lock = threading.Lock()

    peer.state = PeerState(2, False)
    peer.logger = Mock()

    peer.config = SimpleNamespace(num_preferred=1)
    peer.rng = random.Random(0)

    peer.preferred_ids = {1003}
    peer.optimistic_id = 1004

    peer.connections = {}
    changes = []

    for nid in (1002, 1003, 1004):
        peer.state.add_neighbor(nid)
        peer.state.set_neighbor_interested(nid, True)

        conn = SimpleNamespace(
            choking_peer=(nid == 1002),
            upload_lock=threading.Lock()
        )

        def send(data, nid=nid):
            changes.append((nid, data))

            assert sum(
                not c.choking_peer
                for c in peer.connections.values()
            ) <= 2

        conn.send = send
        peer.connections[nid] = conn

    return peer, changes


def test_preferred_chokes_old_before_unchoking_new():
    peer, changes = scheduling_peer()

    peer.state.record_download(1002, 100)

    peer.update_preferred()

    assert changes == [
        (1003, encode(CHOKE)),
        (1002, encode(UNCHOKE))
    ]

    assert peer.preferred_ids == {1002}


def test_optimistic_chokes_old_before_unchoking_new():
    peer, changes = scheduling_peer()

    peer.update_optimistic()

    assert changes == [
        (1004, encode(CHOKE)),
        (1002, encode(UNCHOKE))
    ]

    assert peer.optimistic_id == 1002


def test_empty_preferred_set_is_logged():
    peer, _ = scheduling_peer()

    for nid in peer.connections:
        peer.state.set_neighbor_interested(nid, False)

    peer.update_preferred()

    peer.logger.preferred_neighbors.assert_called_once_with([])