import struct

import pytest

import messages as m


class FakeSocket:
    """Returns pre-split chunks from recv(), never more than asked for."""

    def __init__(self, chunks):
        self.buf = list(chunks)

    def recv(self, n):
        if not self.buf:
            return b""
        chunk = self.buf.pop(0)
        if len(chunk) > n:
            self.buf.insert(0, chunk[n:])
            chunk = chunk[:n]
        return chunk


def split_every(data, size):
    return [data[i:i + size] for i in range(0, len(data), size)]


# ---------------------------------------------------------------- handshake

def test_handshake_layout():
    hs = m.build_handshake(1001)
    assert len(hs) == 32
    assert hs[:18] == b"P2PFILESHARINGPROJ"
    assert hs[18:28] == bytes(10)
    assert hs[28:] == struct.pack(">I", 1001)


def test_handshake_round_trip():
    assert m.parse_handshake(m.build_handshake(123456)) == 123456


def test_handshake_bad_header():
    hs = bytearray(m.build_handshake(1001))
    hs[0:1] = b"X"
    with pytest.raises(ValueError):
        m.parse_handshake(bytes(hs))


def test_handshake_nonzero_padding():
    hs = bytearray(m.build_handshake(1001))
    hs[20] = 1
    with pytest.raises(ValueError):
        m.parse_handshake(bytes(hs))


def test_handshake_wrong_length():
    with pytest.raises(ValueError):
        m.parse_handshake(m.build_handshake(1001)[:31])


def test_read_handshake_split_reads():
    sock = FakeSocket(split_every(m.build_handshake(1002), 5))
    assert m.read_handshake(sock) == 1002


# ----------------------------------------------------------------- messages

@pytest.mark.parametrize("t", [m.CHOKE, m.UNCHOKE, m.INTERESTED, m.NOT_INTERESTED])
def test_no_payload_messages(t):
    assert m.encode(t) == struct.pack(">I", 1) + bytes([t])


def test_length_counts_type_and_payload():
    msg = m.encode(m.BITFIELD, b"\xff\x80")
    assert msg == struct.pack(">I", 3) + bytes([5]) + b"\xff\x80"


def test_have_and_request():
    assert m.encode_have(306) == struct.pack(">IBI", 5, m.HAVE, 306)
    assert m.encode_request(7) == struct.pack(">IBI", 5, m.REQUEST, 7)


def test_piece_encoding():
    data = b"abc"
    assert m.encode_piece(2, data) == struct.pack(">IBI", 8, m.PIECE, 2) + data


def test_decode_index():
    assert m.decode_index(struct.pack(">I", 99)) == 99
    with pytest.raises(ValueError):
        m.decode_index(b"\x00\x01")


def test_decode_piece():
    assert m.decode_piece(struct.pack(">I", 4) + b"data") == (4, b"data")
    assert m.decode_piece(struct.pack(">I", 4)) == (4, b"")
    with pytest.raises(ValueError):
        m.decode_piece(b"\x00")


# ---------------------------------------------------------------- socket IO

def test_recv_exact_joins_short_reads():
    sock = FakeSocket([b"ab", b"c", b"defg"])
    assert m.recv_exact(sock, 5) == b"abcde"
    assert m.recv_exact(sock, 2) == b"fg"


def test_recv_exact_eof_raises():
    sock = FakeSocket([b"ab"])
    with pytest.raises(ConnectionError):
        m.recv_exact(sock, 5)


def test_read_message_stream():
    piece_data = bytes(range(256)) * 10
    stream = (m.encode(m.UNCHOKE) + m.encode_have(12)
              + m.encode_piece(3, piece_data) + m.encode(m.BITFIELD, b"\xc0"))
    sock = FakeSocket(split_every(stream, 7))
    assert m.read_message(sock) == (m.UNCHOKE, b"")
    t, payload = m.read_message(sock)
    assert t == m.HAVE and m.decode_index(payload) == 12
    t, payload = m.read_message(sock)
    assert t == m.PIECE and m.decode_piece(payload) == (3, piece_data)
    assert m.read_message(sock) == (m.BITFIELD, b"\xc0")
    with pytest.raises(ConnectionError):
        m.read_message(sock)


def test_read_message_zero_length():
    sock = FakeSocket([struct.pack(">I", 0)])
    with pytest.raises(ValueError):
        m.read_message(sock)
