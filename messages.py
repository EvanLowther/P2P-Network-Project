# This file is for encoding the messages sent and decoding the messages received over TCP


import struct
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

# Given a peer ID (int)
# -> Return the 32-byte handshake (bytes): header + 10 zero bytes + peer ID

def build_handshake(peer_id: int) -> bytes:
    return HANDSHAKE_HEADER + bytes(10) + struct.pack(">I", peer_id)



# Given 32 bytes of a handshake (bytes)
# -> Return the peer ID inside it (int)
# -> Raise ValueError if the length, header, or zero padding is wrong
# Use indexing in the bytes to turn the last 4 bytes into an int

def parse_handshake(data: bytes) -> int:
    if(len(data)!= HANDSHAKE_LEN):
        raise ValueError
    if(data[0:18] != HANDSHAKE_HEADER or data[18:28]!= bytes(10)):
        raise ValueError
    else:
        return struct.unpack(">I", data[28:32])[0]
        


# Given a socket
# -> Return the peer ID from the handshake it sends (int)
# Uses recv_exact to take in the entire 32 byte handshake 
# -> Uses parse_handshake to parse this to return only the peerID int

def read_handshake(sock) -> int:
    return parse_handshake(recv_exact(sock, HANDSHAKE_LEN))


# ----------------------------------------------------------------- messages


# Given a message type (int) and an optional payload (bytes)
# -> Return the full message ready to send (bytes): length + type + payload

def encode(msg_type: int, payload: bytes = b"") -> bytes:
    return struct.pack(">IB", 1+ len(payload) ,msg_type) + payload


# Given a piece index (int)
# -> Return a full 'have' message for that piece (bytes)

def encode_have(index: int) -> bytes:
    return encode(HAVE, struct.pack(">I", index))


# Given a piece index (int)
# -> Return a full 'request' message for that piece (bytes)

def encode_request(index: int) -> bytes:
    return encode(REQUEST, struct.pack(">I", index))   


# Given a piece index (int) and the piece's data (bytes)
# -> Return a full 'piece' message (bytes)

def encode_piece(index: int, data: bytes) -> bytes:
    return encode(PIECE,struct.pack(">I", index) + data)


# Given the payload of a 'have' or 'request' message (bytes)
# -> Return the piece index inside it (int)
# -> Raise ValueError if the payload is not exactly 4 bytes

def decode_index(payload: bytes) -> int:
    if len(payload) != 4:
        raise ValueError
    return struct.unpack(">I",payload)[0]


# Given the payload of a 'piece' message (bytes)
# -> Return the piece index and the piece data (tuple of int, bytes)
# -> Raise ValueError if the payload is shorter than 4 bytes

def decode_piece(payload: bytes) -> tuple[int, bytes]:
    if len(payload) < 4:
        raise ValueError
    return (struct.unpack(">I",payload[0:4])[0],payload[4:])


# ---------------------------------------------------------------- socket IO

# Given a socket and a byte count n (int)
# -> Return exactly n bytes read from the socket (bytes)
# -> Raise ConnectionError if the socket closes before n bytes arrive

def recv_exact(sock, n: int) -> bytes:
    res = b""
    while len(res) < n:
        chunk = sock.recv(n-len(res))
        if chunk == b"":
            raise ConnectionError
        res += chunk        
    return res

# Given a socket
# -> Return one full message as (message type, payload) (tuple of int, bytes)
# -> Raise ValueError if the length field is 0

def read_message(sock) -> tuple[int, bytes]:
    length = struct.unpack(">I", recv_exact(sock, 4))[0]
    if length == 0:
        raise ValueError
    body = recv_exact(sock, length)
    return (struct.unpack(">B", body[0:1])[0] , body[1:])
