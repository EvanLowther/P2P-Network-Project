"""Wire format: the 32-byte handshake and the 8 length-prefixed message types.

Spec:
  Handshake (32 bytes): b"P2PFILESHARINGPROJ" (18 bytes) + 10 zero bytes
                        + 4-byte big-endian peer ID.
  Message: 4-byte big-endian length + 1-byte type + payload.
           length counts the type byte and the payload, NOT the length field.
  Payloads: choke/unchoke/interested/not interested -> none
            have, request -> 4-byte big-endian piece index
            bitfield      -> bitfield bytes (see bitfield.py)
            piece         -> 4-byte piece index + piece data

Hints: struct.pack(">I", n) packs a big-endian 4-byte unsigned int.
socket.recv(n) may return FEWER than n bytes, so always read through recv_exact.
"""

HANDSHAKE_HEADER = b"P2PFILESHARINGPROJ"
HANDSHAKE_LEN = 32

CHOKE = 0
UNCHOKE = 1
INTERESTED = 2
NOT_INTERESTED = 3
HAVE = 4
BITFIELD = 5
REQUEST = 6
PIECE = 7

MESSAGE_NAMES = {
    CHOKE: "choke",
    UNCHOKE: "unchoke",
    INTERESTED: "interested",
    NOT_INTERESTED: "not interested",
    HAVE: "have",
    BITFIELD: "bitfield",
    REQUEST: "request",
    PIECE: "piece",
}


# ---------------------------------------------------------------- handshake

def build_handshake(peer_id: int) -> bytes:
    """Return the 32-byte handshake for `peer_id`."""
    raise NotImplementedError  # TODO(team)


def parse_handshake(data: bytes) -> int:
    """Validate a 32-byte handshake and return the peer ID inside it.

    Raise ValueError if the length is wrong, the header is wrong, or the
    10 padding bytes are not all zero. (Checking that the ID is the one we
    EXPECTED is the caller's job.)
    """
    raise NotImplementedError  # TODO(team)


def read_handshake(sock) -> int:
    """Read exactly 32 bytes from `sock` and return parse_handshake() of them."""
    raise NotImplementedError  # TODO(team)


# ----------------------------------------------------------------- messages

def encode(msg_type: int, payload: bytes = b"") -> bytes:
    """Return length prefix + type byte + payload, ready to sendall()."""
    raise NotImplementedError  # TODO(team)


def encode_have(index: int) -> bytes:
    raise NotImplementedError  # TODO(team)


def encode_request(index: int) -> bytes:
    raise NotImplementedError  # TODO(team)


def encode_piece(index: int, data: bytes) -> bytes:
    raise NotImplementedError  # TODO(team)


def decode_index(payload: bytes) -> int:
    """Return the piece index from a 'have' or 'request' payload.

    Raise ValueError if the payload is not exactly 4 bytes.
    """
    raise NotImplementedError  # TODO(team)


def decode_piece(payload: bytes) -> tuple[int, bytes]:
    """Split a 'piece' payload into (index, data).

    Raise ValueError if the payload is shorter than 4 bytes.
    """
    raise NotImplementedError  # TODO(team)


# ---------------------------------------------------------------- socket IO

def recv_exact(sock, n: int) -> bytes:
    """Read exactly n bytes from `sock`, looping over short reads.

    Raise ConnectionError if the socket closes (recv returns b"") before
    n bytes arrive.
    """
    raise NotImplementedError  # TODO(team)


def read_message(sock) -> tuple[int, bytes]:
    """Read one framed message and return (msg_type, payload).

    Raise ValueError if the length field is 0 (there would be no type byte).
    """
    raise NotImplementedError  # TODO(team)
