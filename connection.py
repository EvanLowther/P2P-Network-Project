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

from peer_state import PeerState
from bitfield import from_bytes
from messages import (
    CHOKE, UNCHOKE, INTERESTED, NOT_INTERESTED, HAVE, BITFIELD, REQUEST, PIECE, encode, encode_have, encode_request, encode_piece, decode_index, decode_piece, read_message
)
_download_log_lock = threading.Lock()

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
            self.sock.shutdown(2)  #helps stop a thread that may be waiting
        except OSError:
            pass  #socket already closed

        try: #close the socket itself
            self.sock.close()
        except OSError:
            pass  #socket already closed

    def update_interest(self) -> None:
        """Send 'interested' or 'not interested' if our interest changed."""

        #checks if the neighbor has needed pieces
        interested = self.state.is_interesting(self.remote_id)
        if interested != self.sent_interested: #only send if the interest status changed
            if interested: #tells neighbors we want pieces they have
                self.send(encode(INTERESTED))
            else:
                self.send(encode(NOT_INTERESTED))
            
            #remebers the status we sent so we don't have to send it again if we don't need to
            self.sent_interested = interested

    def request_next(self) -> None:
        """If unchoked by the peer, ask state.pick_request() for a piece and
        send a 'request' for it. Do nothing if it returns None."""

        if self.choked_by_peer:
            return  #we are choked, so cannot request pieces from that neighbor

        #if a neighbor has a piece we need, and ask
        #reserve the piece so another neighbor doesn't get the same request
        index = self.state.pick_request(self.remote_id)
        
        if index is not None: #send request if the piece is available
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
        
        finally: #release pieces for this neighbor so another neighbor can have it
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

        self.choked_by_peer = True #don't want pieces from this neighbor
        self.state.release_request(self.remote_id)
        self.process.logger.choked_by(self.remote_id) #log the choke from the neighbor
        self.process.request_from_unchoked() #ask neihnors for unchoked piece

    def on_unchoke(self, payload: bytes) -> None:

        self.choked_by_peer = False #request pieces from this neighbor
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

        #convert bytes to bitfield, update neighbors bitfield and interest
        bits = from_bytes(payload, self.process.config.num_pieces)
        self.state.set_neighbor_bitfield(self.remote_id, bits)
        self.update_interest()
        self.process.check_termination()

    def on_request(self, payload: bytes) -> None:

        if self.choking_peer:
            return  #we are choking neighbor, ignore the piece request

        index = decode_index(payload)

        if not self.state.has_piece(index):
            return  #we don't have the piece, ignore the request

        #read requested piece, send to neighbor
        data = self.process.storage.read_piece(index)
        self.send(encode_piece(index, data))

    def on_piece(self, payload: bytes) -> None:
        
        index, data = decode_piece(payload)

        #save piece to storage and update state
        self.process.storage.write_piece(index, data)
        self.state.record_download(self.remote_id, len(data))

        with _download_log_lock:
            count = self.state.complete_piece(self.remote_id, index)
            self.process.logger.downloaded_piece(index, self.remote_id, count)

            if count == self.process.config.num_pieces:
                with self.process.complete_lock:
                    if not self.process.completed_logged:
                        self.process.logger.completed_file()
                        self.process.completed_logged = True

        #tell neighbors we have this piece, update interest, and request next piece if unchoked
        self.process.broadcast_have(index)
        self.process.reevaluate_interest()

        #ask for the next piece if we are still unchoked
        if not self.choked_by_peer:
            self.request_next()

        #check if the download is complete
        self.process.check_termination()
