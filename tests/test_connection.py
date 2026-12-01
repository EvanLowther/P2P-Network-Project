import pytest
import threading
from unittest.mock import Mock, patch

from connection import Connection
from peer_state import PeerState
from config import CommonConfig
from messages import (
    CHOKE, UNCHOKE, INTERESTED, NOT_INTERESTED,
    HAVE, BITFIELD, REQUEST, PIECE,
    encode, encode_have, encode_request, encode_piece
)


def create_connection(num_pieces=3):
    process = Mock()
    process.download_lock = threading.Lock()
    process.completed_logged = False
    process.state = PeerState(num_pieces, False)
    process.state.add_neighbor(1002)
    process.state.set_neighbor_bitfield(1002, [True] * num_pieces)

    process.config = CommonConfig(
        num_preferred=2,
        unchoke_interval=5,
        optimistic_interval=15,
        file_name="test.dat",
        file_size=num_pieces,
        piece_size=1
    )

    process.storage.read_piece.return_value = b"x"
    process.storage.write_piece.return_value = True
    process.storage.has_piece.return_value = True
    process.storage.all_pieces.return_value = True

    sock = Mock()
    conn = Connection(sock, 1002, process)

    return conn, process, sock


def test_connection_init():
    conn, process, sock = create_connection()

    assert conn.sock == sock
    assert conn.remote_id == 1002
    assert conn.choked_by_peer is True
    assert conn.sent_interested is None
    assert conn.choking_peer is True


def test_send():
    conn, process, sock = create_connection()

    conn.send(b"hello")

    sock.sendall.assert_called_once_with(b"hello")


def test_update_interest_sends_interested():
    conn, process, sock = create_connection()

    conn.update_interest()

    sock.sendall.assert_called_once_with(encode(INTERESTED))
    assert conn.sent_interested is True


def test_update_interest_sends_not_interested():
    conn, process, sock = create_connection()

    process.state.set_neighbor_bitfield(1002, [False] * 3)

    conn.update_interest()

    sock.sendall.assert_called_once_with(encode(NOT_INTERESTED))
    assert conn.sent_interested is False


def test_update_interest_does_not_send_duplicate():
    conn, process, sock = create_connection()

    conn.update_interest()
    sock.sendall.reset_mock()

    conn.update_interest()

    sock.sendall.assert_not_called()


def test_on_choke():
    conn, process, sock = create_connection()

    conn.on_choke(b"")

    assert conn.choked_by_peer is True


def test_on_unchoke():
    conn, process, sock = create_connection()

    conn.on_unchoke(b"")

    assert conn.choked_by_peer is False


def test_on_have():
    conn, process, sock = create_connection()

    conn.on_have((1).to_bytes(4, byteorder="big"))

    process.check_termination.assert_called_once()


def test_on_bitfield():
    conn, process, sock = create_connection()

    payload = bytes([0b10100000])

    conn.on_bitfield(payload)

    process.check_termination.assert_called_once()


def test_on_request_sends_piece():
    conn, process, sock = create_connection()

    conn.choking_peer = False

    # Mark piece 1 as one that our peer has.
    process.state.complete_piece(1002, 1)

    process.storage.read_piece.return_value = b"x"

    conn.on_request((1).to_bytes(4, byteorder="big"))

    sock.sendall.assert_called_once()


def test_on_request_ignored_when_choking():
    conn, process, sock = create_connection()

    conn.choking_peer = True

    conn.on_request((1).to_bytes(4, byteorder="big"))

    sock.sendall.assert_not_called()


def test_on_piece():
    conn, process, sock = create_connection(num_pieces=1)

    payload = (0).to_bytes(4, byteorder="big") + b"x"

    conn.on_piece(payload)

    process.broadcast_have.assert_called_once_with(0)
    process.check_termination.assert_called_once()


def test_handle_unknown_message():
    conn, process, sock = create_connection()

    conn.handle(99, b"")


def test_close():
    conn, process, sock = create_connection()

    conn.close()

    sock.close.assert_called_once()


def test_run_cleans_up_when_connection_closes():
    conn, process, sock = create_connection()

    # Track whether the request was released when the connection closes.
    with patch.object(
        process.state,
        "release_request",
        wraps=process.state.release_request
    ) as release_mock:

        # Simulate the socket closing when the receive loop tries to read.
        with patch("connection.read_message", side_effect=ConnectionError):
            conn.run()

        release_mock.assert_called_once_with(1002)

    process.on_connection_closed.assert_called_once_with(conn)

def test_duplicate_piece_is_not_written_logged_or_counted_twice():
    conn, process, _ = create_connection(num_pieces=1)

    payload = b'\x00\x00\x00\x00x'

    conn.on_piece(payload)
    conn.on_piece(payload)

    process.storage.write_piece.assert_called_once_with(0, b'x')

    process.logger.downloaded_piece.assert_called_once_with(
        0, 1002, 1
    )

    process.logger.completed_file.assert_called_once()
    process.broadcast_have.assert_called_once_with(0)

    assert process.state.take_rates() == {1002: 1.0}


def test_choke_cannot_overtake_piece_response():
    from peerProcess import PeerProcess

    conn, process, sock = create_connection()

    conn.choking_peer = False
    process.state.complete_piece(1002, 1)

    entered = threading.Event()
    resume = threading.Event()
    attempted = threading.Event()

    def read_piece(index):
        entered.set()
        assert resume.wait(2)
        return b'x'

    def choke():
        attempted.set()
        PeerProcess.set_choked(None, conn, True)

    process.storage.read_piece.side_effect = read_piece

    request_thread = threading.Thread(
        target=conn.on_request,
        args=(b'\x00\x00\x00\x01',)
    )

    choke_thread = threading.Thread(target=choke)

    request_thread.start()

    try:
        assert entered.wait(2)

        choke_thread.start()

        assert attempted.wait(2)
        assert not conn.upload_lock.acquire(blocking=False)

    finally:
        resume.set()
        request_thread.join(2)

        if choke_thread.ident is not None:
            choke_thread.join(2)

    assert not request_thread.is_alive()
    assert not choke_thread.is_alive()

    assert [
        call.args[0]
        for call in sock.sendall.call_args_list
    ] == [
        encode_piece(1, b'x'),
        encode(CHOKE)
    ]


def test_choke_releases_pending_request_after_send():
    conn, process, sock = create_connection()

    conn.choked_by_peer = False

    entered = threading.Event()
    resume = threading.Event()
    attempted = threading.Event()

    def send(data):
        entered.set()
        assert resume.wait(2)

    def choke():
        attempted.set()
        conn.on_choke(b'')

    sock.sendall.side_effect = send

    request_thread = threading.Thread(
        target=conn.request_next
    )

    choke_thread = threading.Thread(target=choke)

    request_thread.start()

    try:
        assert entered.wait(2)

        choke_thread.start()

        assert attempted.wait(2)
        assert not conn.request_lock.acquire(blocking=False)
        assert process.state.pending.get(1002) is not None

    finally:
        resume.set()
        request_thread.join(2)

        if choke_thread.ident is not None:
            choke_thread.join(2)

    assert not request_thread.is_alive()
    assert not choke_thread.is_alive()

    assert conn.choked_by_peer
    assert not process.state.pending
    assert not process.state.requested