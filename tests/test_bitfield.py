import pytest

import bitfield as bf


def test_num_bytes():
    assert bf.num_bytes(1) == 1
    assert bf.num_bytes(8) == 1
    assert bf.num_bytes(9) == 2
    assert bf.num_bytes(306) == 39


def test_piece_zero_is_high_bit():
    bits = [True] + [False] * 7
    assert bf.to_bytes(bits) == b"\x80"


def test_bit_order_within_byte():
    bits = [False, True, False, False, False, False, False, True]
    assert bf.to_bytes(bits) == bytes([0b01000001])


def test_second_byte():
    bits = [False] * 8 + [True] + [False] * 7
    assert bf.to_bytes(bits) == b"\x00\x80"


def test_spare_bits_are_zero_for_306_pieces():
    data = bf.to_bytes([True] * 306)
    assert len(data) == 39
    assert data[:38] == b"\xff" * 38
    assert data[38] == 0b11000000


def test_round_trip():
    bits = [i % 3 == 0 for i in range(306)]
    assert bf.from_bytes(bf.to_bytes(bits), 306) == bits


def test_from_bytes_ignores_spare_bits():
    assert bf.from_bytes(b"\xff", 3) == [True, True, True]


def test_from_bytes_wrong_length():
    with pytest.raises(ValueError):
        bf.from_bytes(b"\x00" * 38, 306)
