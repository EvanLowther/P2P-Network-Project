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
    process.complete_lock = threading.Lock()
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