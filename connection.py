"""One Connection (a thread) per neighbor, created after the handshake succeeds.

The thread runs a receive loop: read_message() -> handle() -> on_<type>().
Other threads (e.g. broadcast_have from a different connection) also call
send() on this connection, so send() must use its own lock so two messages
never interleave on the socket.

Per-connection flags (only this connection's logic uses them):
  choked_by_peer      True until we get 'unchoke'; set again on 'choke'
  sent_interested     what we last told them (None = nothing sent yet), so we
                      only send interested/not interested when it CHANGES
  choking_peer        whether WE are choking THEM (update_choking sets this)

Handler behavior (log with the matching PeerLogger method in every case):
  choke          set choked_by_peer; state.release_request(remote_id) so the
                 piece we were waiting on can be requested elsewhere
  unchoke        clear choked_by_peer; request_next()
  interested     state.set_neighbor_interested(remote_id, True)
  not interested state.set_neighbor_interested(remote_id, False)
  have           state.neighbor_got_piece; update_interest(); if unchoked,
                 request_next(); process.check_termination()
  bitfield       state.set_neighbor_bitfield(from_bytes(...)); update_interest();
                 process.check_termination()
  request        if we are choking them, ignore it; otherwise read the piece
                 from storage and send a 'piece' message
  piece          storage.write_piece; count = state.complete_piece(...);
                 log downloaded_piece; if that piece completed the file, log
                 completed_file (exactly once); process.broadcast_have(index);
                 process.reevaluate_interest(); request_next() if still
                 unchoked; process.check_termination()
"""

import threading
import traceback
import socket

from peer_state import PeerState
from bitfield import from_bytes
from messages import (
    CHOKE, UNCHOKE, INTERESTED, NOT_INTERESTED, HAVE, BITFIELD, REQUEST, PIECE, encode, encode_have, encode_request, encode_piece, decode_index, decode_piece, read_message
)

class Connection(threading.Thread):
    def __init__(self, sock, remote_id: int, process):
        """`process` is the owning PeerProcess. Use it for my_id, state,
        storage, logger, config, broadcast_have(), reevaluate_interest(),
        check_termination() and on_connection_closed().
        """
        #all connections get their own thread so peers can communicate w/ more than one neighbor at once
        super().__init__(daemon=True, name=f"conn-{remote_id}")
        self.sock = sock
        self.remote_id = remote_id
        self.process = process

        #multiple threads could send messages on the same socket
        #implement a lock to prevent multiple threads from sending at the same time
        self.send_lock = threading.Lock()
        self.upload_lock = threading.Lock()
        self.request_lock = threading.Lock()
        self.interest_lock = threading.Lock()
        
        #start choked by the neighbor, "None" means no interest has been sent yet
        self.choked_by_peer = True
        self.sent_interested = None 

        #choke the neighbor
        self.choking_peer = True

    @property
    def state(self) -> PeerState:
        #every connection in this peer shares the same PeerState
        return self.process.state

    # ------------------------------------------------------------- sending

    def send(self, data: bytes) -> None:
        """sendall(data) under the send lock. Swallow OSError if the socket
        is already closed (the receive loop will notice and clean up)."""

        try: #only one thread sent at a time
            with self.send_lock:
                self.sock.sendall(data)
        except OSError:
            pass  #socket already closed, receive loop will detect it and clean up

    def close(self) -> None:
        """Close the socket (unblocks the receive loop)."""

        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass  #socket already closed

        try: #close the socket itself
            self.sock.close()
        except OSError:
            pass  #socket already closed

    def update_interest(self) -> None:
        with self.interest_lock:
            interested = self.state.is_interesting(self.remote_id)

            if interested != self.sent_interested:
                if interested:
                    self.send(encode(INTERESTED))
                else:
                    self.send(encode(NOT_INTERESTED))

                self.sent_interested = interested

    def request_next(self) -> None:
        with self.request_lock:
            if self.choked_by_peer:
                return

            index = self.state.pick_request(self.remote_id)

            if index is not None:
                self.send(encode_request(index))

    # ------------------------------------------------------------- receiving

    def run(self) -> None:
        """Loop: read_message(), then handle(). Stop on ConnectionError or
        OSError. Afterwards (in a finally block): state.release_request() and
        process.on_connection_closed(self)."""

        try: #if the connection is active, listen for messages
            while True:
                msg_type, payload = read_message(self.sock)
                self.handle(msg_type, payload)
        except (ConnectionError, OSError, ValueError, IndexError):
            pass  #socket closed or error, exit loop
        except Exception:
            traceback.print_exc() #Ensures bugs in code are printed
        
        finally:
            self.close()

            with self.request_lock:
                self.choked_by_peer = True
                self.state.release_request(self.remote_id)

            self.process.on_connection_closed(self)

    def handle(self, msg_type: int, payload: bytes) -> None:
        """Dispatch to the on_* method for msg_type. Ignore unknown types."""

        handlers = { #each function is mapped to the protocol message type
            CHOKE: self.on_choke,
            UNCHOKE: self.on_unchoke,
            INTERESTED: self.on_interested,
            NOT_INTERESTED: self.on_not_interested,
            HAVE: self.on_have,
            BITFIELD: self.on_bitfield,
            REQUEST: self.on_request,
            PIECE: self.on_piece
        }

        handler = handlers.get(msg_type) #finds the handler for the message we received
        
        if handler:
            handler(payload)
        else:
            pass  #unknown message type

    def on_choke(self, payload: bytes) -> None:
        with self.request_lock:
            self.choked_by_peer = True
            self.state.release_request(self.remote_id)

        self.process.logger.choked_by(self.remote_id)
        self.process.request_from_unchoked()


    def on_unchoke(self, payload: bytes) -> None:
        with self.request_lock:
            self.choked_by_peer = False

        self.process.logger.unchoked_by(self.remote_id)
        self.request_next()

    def on_interested(self, payload: bytes) -> None:

        #does the neighbor want our piece? update records and log the interest message
        self.state.set_neighbor_interested(self.remote_id, True)
        self.process.logger.received_interested(self.remote_id)

    def on_not_interested(self, payload: bytes) -> None:

        #record the neighbor doesn't want pieces, log the not interested message
        self.state.set_neighbor_interested(self.remote_id, False)
        self.process.logger.received_not_interested(self.remote_id)

    def on_have(self, payload: bytes) -> None:

        index = decode_index(payload)

        #update the bitfield to show the new piece the neighbor has
        self.state.neighbor_got_piece(self.remote_id, index)
        self.update_interest()
        self.process.logger.received_have(self.remote_id, index)

        if not self.choked_by_peer:
            self.request_next() #request piece if we are unchoked

        self.process.check_termination()

    def on_bitfield(self, payload: bytes) -> None:
        bits = from_bytes(
            payload, self.process.config.num_pieces
        )

        self.state.set_neighbor_bitfield(self.remote_id, bits)

        self.update_interest()
        self.request_next()
        self.process.check_termination()

    def on_request(self, payload: bytes) -> None:
        with self.upload_lock:
            if self.choking_peer:
                return

            index = decode_index(payload)

            if not self.state.has_piece(index):
                return

            data = self.process.storage.read_piece(index)
            self.send(encode_piece(index, data))

    def on_piece(self, payload: bytes) -> None:
        index, data = decode_piece(payload)

        with self.process.download_lock:
            if self.state.has_piece(index):
                self.state.complete_piece(self.remote_id, index)

            else:
                self.process.storage.write_piece(index, data)
                count = self.state.complete_piece(self.remote_id, index)

                self.state.record_download(self.remote_id, len(data))

                self.process.logger.downloaded_piece(
                    index, self.remote_id, count
                )

                if count == self.process.config.num_pieces:
                    if not self.process.completed_logged:
                        self.process.logger.completed_file()
                        self.process.completed_logged = True

                self.process.broadcast_have(index)
                self.process.reevaluate_interest()

        self.process.request_from_unchoked()
        self.process.check_termination()