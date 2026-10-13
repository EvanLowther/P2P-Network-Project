"""Piece storage inside peer_<ID>/.

Design: one file, peer_<ID>/<FileName>.
  - Seed (has_file=True): the file already exists; it must be exactly
    file_size bytes (raise ValueError otherwise, or FileNotFoundError if missing).
  - Leecher (has_file=False): create/overwrite the file and preallocate it to
    file_size bytes (e.g. f.truncate(file_size)), then write each piece at its
    offset (index * piece_size) as it arrives. When every piece is written the
    file is complete, so there is no separate assembly step.

Several connection threads read and write at the same time, so guard the
file handle with a lock (seek + read/write must happen together).
"""


from config import CommonConfig
import os
import threading 

class PieceStorage:
    def __init__(self, peer_dir: str, config: CommonConfig, has_file: bool):
        #Open or create the data file depending on if you are a seeder or leecher
        #Seeder has full file already and leecher is downloading file (reserve space)
        #Create peer_direcory if it doesnt exist
        self.config = config 
        self.lock = threading.Lock() #Lock per storage object so threads take turns on the file
        os.makedirs(peer_dir, exist_ok=True)
        self._path = os.path.join(peer_dir, config.file_name)

        if has_file:
            actual = os.path.getsize(self._path)
            if actual != config.file_size: #Reject wrong file in seed folder before opening
                raise ValueError(f"{self._path} is {actual} bytes, expeced {config.file_size}")
            self.file = open(self._path, "r+b") #seed file, contents kept, read and write in binary
        else:
            self.file = open(self._path, "w+b") #Leacher creates file or writes over(wipes) partial one
            self.file.truncate(config.file_size) #If file smaller than config fill until their sizes match

    @property
    def path(self) -> str:
        return self._path #Returns path 

    def read_piece(self, index: int) -> bytes:
        #Returns bytes of index piece
        offset = index * self.config.piece_size
        length = self.config.piece_length(index)
        with self.lock:
            self.file.seek(offset)
            return self.file.read(length)

    def write_piece(self, index: int, data: bytes) -> None:

        #Checks that length first so we do not write to a wrong file
        size = self.config.piece_length(index)
        if len(data) != size: raise ValueError(f"piece {index} should be {size} bytes not {len(data)}") 
        offset = index * self.config.piece_size
        with self.lock:
            self.file.seek(offset) #Move to proper byte 
            self.file.write(data) #Write piece 
            self.file.flush() #Writes buffered data to be read


    def close(self) -> None:
        #Takes lock to ensure that it does not close file while a thread is reading/writing
        with self.lock:
            self.file.close()
