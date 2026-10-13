# P2P File Sharing (BitTorrent-style)

## Team
- Evan Lowther
- Zarraf Rayan
- Labib Hossain 
- Lauren Hylan


## Requirements
- Python 3.10+ (standard library only for the peer program)
- `pytest` for the unit tests: `pip install -r requirements-dev.txt`

## Running a peer
From the working directory (the one containing `Common.cfg` and `PeerInfo.cfg`):

```
python peerProcess.py 1001
```

Start peers in the order they appear in `PeerInfo.cfg`. Peers marked `1` in
`PeerInfo.cfg` must already have the complete file at `peer_<ID>/<FileName>`.
Each peer writes `log_peer_<ID>.log` in the working directory.

To create the `peer_<ID>/` folders and a random test file for the seeds:

```
python tools/setup_peers.py
```

## Testing
```
python -m pytest tests/                # unit tests (no network)
python tools/run_local.py --peers 3    # launches N local peers and verifies the run
python tools/verify_run.py runs/<dir>  # re-check a finished run
```

## Testing with the official samples
Canvas provides two sample sets: a small one with 9 peers, 2 seeds and a ~2 MB file, and a large one with 6 peers and a ~24 MB file.

1. Download `project_config_file_small.zip` and `project_config_file_large.zip`
   from Canvas → Files → Project.
2. Put both zips (still zipped, not renamed) in [`samples/`](samples/). They
   are gitignored, so they never get committed.
3. Run them:
   ```
   python tools/run_local.py --sample small
   python tools/run_local.py --sample large
   ```
   Each command unpacks a copy into `runs/`, renames `1001/` → `peer_1001/`,
   moves every peer to `localhost` with its own port, launches the peers in
   order, and verifies the run.

To run the peers by hand in separate terminals instead:
```
python tools/sample_setup.py small --run-dir runs/small
cd runs/small
python ../../peerProcess.py 1001     # one terminal per peer, in PeerInfo.cfg order
python ../../peerProcess.py 1002
...
cd ../.. && python tools/verify_run.py runs/small
```

## Layout
| File | Purpose |
|---|---|
| `peerProcess.py` | Entry point; listener, dialing, handshake, termination |
| `config.py` | Parses `Common.cfg` and `PeerInfo.cfg` |
| `messages.py` | Handshake and message encoding/decoding, `recv_exact` |
| `bitfield.py` | Packs/unpacks bitfields (piece 0 = high bit of byte 0) |
| `peer_state.py` | Shared state: our pieces, neighbor bitfields, outstanding requests |
| `connection.py` | One thread per neighbor: receive loop and message handlers |
| `storage.py` | Reads/writes pieces in `peer_<ID>/` |
| `logger.py` | Writes the required log lines |
| `scheduler.py` | Preferred / optimistic neighbor selection (second half) |
| `tests/` | pytest unit tests |
| `tools/` | Local launcher, run verifier, peer folder setup |

## Progress checklist

### Midpoint (due Oct 15, 11:59 pm)

The midpoint requires 500+ lines of code that compiles, plus this README with our names.
The goal is about 500 lines of code written and the program does not need to run yet. 

**Foundations (no networking)** Each module has its own unit tests.
- [x] `config.py`: parse `Common.cfg` and `PeerInfo.cfg`; piece count and last-piece size (`tests/test_config.py`)
- [x] `bitfield.py`: pack/unpack, piece 0 = high bit, spare bits zero (`tests/test_bitfield.py`)
- [x] `messages.py`: handshake build/parse, all 8 message types, `recv_exact`, `read_message` (`tests/test_messages.py`)
- [x] `storage.py`: seed reads existing file; leecher preallocates and writes pieces by offset (`tests/test_storage.py`)
- [ ] `logger.py`: every log line with the exact spec wording, thread-safe, flushed (`tests/test_logger.py`)

**Connecting peers**
- [ ] `peer_state.py`: our bitfield, neighbor bitfields, requested set, pending requests (`tests/test_peer_state.py`)
- [ ] `peerProcess.py`: `main()` parses the peer ID; `__init__` loads configs, storage, logger and state
- [ ] `peerProcess.py`: listener thread accepts connections from later peers
- [ ] `peerProcess.py`: dial every earlier peer, retrying until it is up
- [ ] `peerProcess.py`: handshake sent and validated (header and expected peer ID)
- [ ] "makes a connection to" / "is connected from" logs
- [ ] `connection.py`: `send`, `close`, per-neighbor receive loop (`run`) and message dispatch (`handle`)
- [ ] Optional checkpoint: 3 peers start in order and connect with correct logs

  ```
  python tools/setup_peers.py
  rm -f log_peer_*.log
  python peerProcess.py 1001      # one terminal per peer, in this order
  python peerProcess.py 1002
  python peerProcess.py 1003
  ```
  After a few seconds, stop them with Ctrl+C and run `cat log_peer_*.log`. 1001 should be
  connected from 1002 and 1003; 1002 should connect to 1001 and be connected from 1003;
  1003 should connect to 1001 and 1002.

**Midpoint submission**
- [x] Team names in this README
- [ ] About 500 lines of team-written code, with comments in our own words
- [ ] `python -m py_compile *.py` succeeds (unfinished functions may stay as stubs)
- [ ] Tests pass for every finished module
- [ ] Archive submitted on Canvas

### Final (due Dec 1, 11:59 pm)

**Changing pieces**
- [ ] Send bitfield as the first message (skip it if we have no pieces)
- [ ] Send `interested` / `not interested` on bitfield, on `have`, and after each new piece
- [ ] Handle `have` and keep neighbor bitfields up to date
- [ ] Stand-in `update_choking()`: unchoke every neighbor
- [ ] On `unchoke`: request one random piece; request the next one only after it arrives
- [ ] Serve `request` with `piece`
- [ ] On `piece`: write it, log it, broadcast `have`, re-check interest
- [ ] On `choke`: release the pending request so another neighbor can supply that piece
- [ ] "downloaded the complete file" logged exactly once
- [ ] Exit only when every peer has the whole file
- [ ] Checkpoint: `python tools/run_local.py --peers 3` passes all checks
- [ ] Checkpoint: small official sample passes (`python tools/run_local.py --sample small`)

**Choking and unchoking**
- [ ] Track bytes downloaded from each neighbor per unchoking interval
- [ ] `scheduler.py`: `select_preferred()` picks the top k by download rate with random tie-breaks, or a random k if we have the complete file
- [ ] `scheduler.py`: `select_optimistic()` picks a random neighbor that is choked and interested
- [ ] Preferred-neighbor timer every `UnchokingInterval` seconds
- [ ] Optimistic-unchoke timer every `OptimisticUnchokingInterval` seconds
- [ ] Send `choke` / `unchoke` only when a neighbor's state changes; keep the optimistic neighbor unchoked
- [ ] Ignore `request` messages from neighbors we are choking
- [ ] "preferred neighbors" and "optimistically unchoked neighbor" logs
- [ ] Unit tests for the selection functions

**Testing**
- [ ] Tested with 2, 3 and 6 peers, and with a file smaller than one piece
- [ ] Peers started out of order, or late, still connect
- [ ] Runs with 2 seeds, 10 peers, and a demo-sized file (20 MB+, `PieceSize 16384`)
- [ ] Large official sample passes (`python tools/run_local.py --sample large`)
- [ ] No run-away processes; every peer exits cleanly
- [ ] Multi-host run (Docker Compose, laptops on one network, or CISE servers on our own port)

**Deliverables**
- [ ] Clear comments in our own words throughout the code
- [ ] Final report (1-3 pages): members, degree of completion, how to run, division of work, contribution question, AI-use disclosure
- [ ] 5-8 minute demo video on multiple machines
- [ ] Archive submitted on Canvas
