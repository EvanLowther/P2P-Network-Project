"""Conversion between a list of booleans and the wire 'bitfield' payload.

Spec: byte 0 holds pieces 0-7 from HIGH bit to LOW bit, byte 1 holds
pieces 8-15, and so on. Spare bits at the end of the last byte are 0.
So 306 pieces -> 39 bytes (the last byte uses only its top 2 bits).
"""

# Given the number of pieces (aka the bits in the bitfield) 
# -> Return number of bytes needed to store them

def num_bytes(num_pieces: int) -> int:
    return (num_pieces // 8) + (1 if num_pieces%8 !=0 else 0)
   
# Given a list of booleans (respresenting the bitfield)
# -> Return a byte object b"\x141\x122"
# This function works by making a bitstring of 1's and 0's using the list of booleans
# and then cutting up that but string into byte sized pieces and adding those groups of
# integers representing bytes into a byte array and using bytes to convert

def to_bytes(pieces: list[bool]) -> bytes:
    bitString = ""
    for i, piece in enumerate(pieces):
        bitString += "1" if piece else "0"
    while len(bitString) != num_bytes(len(pieces)) * 8:
        bitString += "0"
    byteList = []
    for i in range(0, len(bitString), 8):
        byte = bitString[i:i+8]
        byteList.append(int(byte, 2))
    return bytes(byteList)

# Given a byte object 
# -> Return a list of booleans for the bitfield
# This function works by appending an empty list with booleans depending on whether the 
# the exact bit field in the data for this bit is "1" or "0"

def from_bytes(data: bytes, num_pieces: int) -> list[bool]:

    if len(data) != num_bytes(num_pieces):
        raise ValueError
    res = []
    for i in range(num_pieces):
        if f"{data[i // 8]:08b}"[i%8] == "1":
            res.append(True)
        else:
            res.append(False)
    return res 
