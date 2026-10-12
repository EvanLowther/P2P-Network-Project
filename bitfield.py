"""Conversion between a list of booleans and the wire 'bitfield' payload.

Spec: byte 0 holds pieces 0-7 from HIGH bit to LOW bit, byte 1 holds
pieces 8-15, and so on. Spare bits at the end of the last byte are 0.
So 306 pieces -> 39 bytes (the last byte uses only its top 2 bits).
"""


def num_bytes(num_pieces: int) -> int:
    """Number of bytes needed to hold `num_pieces` bits."""
    raise NotImplementedError  # TODO(team)


def to_bytes(bits: list[bool]) -> bytes:
    """Pack bits[i] (True = we have piece i) into wire format."""
    raise NotImplementedError  # TODO(team)


def from_bytes(data: bytes, num_pieces: int) -> list[bool]:
    """Unpack a wire bitfield into a list of `num_pieces` booleans.

    Raise ValueError if len(data) != num_bytes(num_pieces). Spare bits are
    ignored.
    """
    raise NotImplementedError  # TODO(team)
