import threading
import peerProcess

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
    peer = peerProcess.PeerProcess.__new__(peerProcess.PeerProcess)
    peer.done = threading.Event()
    peer.other_ids = [1002]

    class FakeState:
        def everyone_complete(self, ids):
            return ids == [1002]

    peer.state = FakeState()

    peer.check_termination()

    assert peer.done.is_set()
