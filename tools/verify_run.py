"""Check a finished run: file contents, log wording, and protocol invariants.

Usage:
    python tools/verify_run.py runs/<dir>     # or "." for the project root

Checks:
  - every peer's peer_<ID>/<FileName> exists and matches the original SHA-256
  - every log line matches one of the spec's log formats, with the right peer ID
  - each peer logs "makes a connection" to every earlier peer and
    "is connected from" every later peer
  - downloads: no duplicate piece indices, the count goes up by exactly one per
    line, and it ends at the total number of pieces
  - each non-seed logs "downloaded the complete file" exactly once, after its
    last piece; seeds never log downloads
  - every preferred-neighbors line lists at most k IDs
"""

import os
import re
import sys

from setup_peers import SHA_FILE, parse_common, parse_peers, sha256_file

EVENTS = {
    "made_connection": r"Peer (\d+) makes a connection to Peer (\d+)\.",
    "connected_from": r"Peer (\d+) is connected from Peer (\d+)\.",
    "preferred": r"Peer (\d+) has the preferred neighbors ((?:\d+(?:,\d+)*)?)\.",
    "optimistic": r"Peer (\d+) has the optimistically unchoked neighbor (\d+)\.",
    "unchoked_by": r"Peer (\d+) is unchoked by (\d+)\.",
    "choked_by": r"Peer (\d+) is choked by (\d+)\.",
    "have": r"Peer (\d+) received the 'have' message from (\d+) for the piece (\d+)\.",
    "interested": r"Peer (\d+) received the 'interested' message from (\d+)\.",
    "not_interested": r"Peer (\d+) received the 'not interested' message from (\d+)\.",
    "downloaded": r"Peer (\d+) has downloaded the piece (\d+) from (\d+)\. "
                  r"Now the number of pieces it has is (\d+)\.",
    "complete": r"Peer (\d+) has downloaded the complete file\.",
}
EVENTS = {name: re.compile(rx) for name, rx in EVENTS.items()}


def parse_line(line):
    """Return (event name, match) or (None, None) if the line is not in spec format."""
    _ts, sep, text = line.partition(": ")
    if not sep:
        return None, None
    for name, rx in EVENTS.items():
        match = rx.fullmatch(text)
        if match:
            return name, match
    return None, None


def check_peer_log(path, pid, position, peers, num_pieces, k, is_seed):
    problems = []
    all_ids = {p[0] for p in peers}
    earlier = {p[0] for p in peers[:position]}
    later = {p[0] for p in peers[position + 1:]}
    dialed, accepted = set(), set()
    seen_pieces = set()
    last_count = 0
    downloads = 0
    complete_lines = []

    with open(path) as f:
        lines = [ln.rstrip("\n") for ln in f if ln.strip()]

    for lineno, line in enumerate(lines, 1):
        name, match = parse_line(line)
        where = f"log_peer_{pid}.log:{lineno}"
        if name is None:
            problems.append(f"{where}: not in spec format: {line!r}")
            continue
        if int(match.group(1)) != pid:
            problems.append(f"{where}: line is about Peer {match.group(1)}, not {pid}")
        if name == "made_connection":
            dialed.add(int(match.group(2)))
        elif name == "connected_from":
            accepted.add(int(match.group(2)))
        elif name == "preferred":
            ids = match.group(2).split(",") if match.group(2) else []
            if len(ids) > k:
                problems.append(f"{where}: {len(ids)} preferred neighbors > k={k}")
        elif name == "downloaded":
            index, sender, count = int(match.group(2)), int(match.group(3)), int(match.group(4))
            downloads += 1
            if index >= num_pieces:
                problems.append(f"{where}: piece index {index} out of range")
            if index in seen_pieces:
                problems.append(f"{where}: piece {index} downloaded twice")
            seen_pieces.add(index)
            if sender not in all_ids or sender == pid:
                problems.append(f"{where}: piece came from unknown peer {sender}")
            if count != last_count + 1:
                problems.append(f"{where}: piece count went {last_count} -> {count}")
            last_count = count
        elif name == "complete":
            complete_lines.append(lineno)
            if last_count != num_pieces and not is_seed:
                problems.append(f"{where}: complete-file logged with only {last_count}/{num_pieces} pieces")

    if dialed != earlier:
        problems.append(f"Peer {pid}: dialed {sorted(dialed)}, expected earlier peers {sorted(earlier)}")
    if accepted != later:
        problems.append(f"Peer {pid}: accepted {sorted(accepted)}, expected later peers {sorted(later)}")
    if is_seed:
        if downloads:
            problems.append(f"Peer {pid}: seed logged {downloads} piece downloads")
        if complete_lines:
            problems.append(f"Peer {pid}: seed logged 'downloaded the complete file'")
    else:
        if last_count != num_pieces:
            problems.append(f"Peer {pid}: ended with {last_count}/{num_pieces} pieces")
        if len(complete_lines) != 1:
            problems.append(f"Peer {pid}: 'downloaded the complete file' logged {len(complete_lines)} times")
    return problems, downloads


def verify(run_dir, quiet=False):
    """Run every check on `run_dir`. Print a report and return the problem list."""
    common = parse_common(os.path.join(run_dir, "Common.cfg"))
    peers = parse_peers(os.path.join(run_dir, "PeerInfo.cfg"))
    file_name = common["FileName"]
    file_size = int(common["FileSize"])
    piece_size = int(common["PieceSize"])
    k = int(common["NumberOfPreferredNeighbors"])
    num_pieces = -(-file_size // piece_size)

    sha_path = os.path.join(run_dir, SHA_FILE)
    if os.path.exists(sha_path):
        with open(sha_path) as f:
            expected_sha = f.read().strip()
    else:
        seed = next(p for p in peers if p[3])
        expected_sha = sha256_file(os.path.join(run_dir, f"peer_{seed[0]}", file_name))

    problems = []
    rows = []
    for position, (pid, _host, _port, is_seed) in enumerate(peers):
        data_path = os.path.join(run_dir, f"peer_{pid}", file_name)
        if not os.path.exists(data_path):
            file_status = "MISSING"
            problems.append(f"Peer {pid}: {data_path} does not exist")
        elif os.path.getsize(data_path) != file_size:
            file_status = "WRONG SIZE"
            problems.append(f"Peer {pid}: file is {os.path.getsize(data_path)} bytes, expected {file_size}")
        elif sha256_file(data_path) != expected_sha:
            file_status = "BAD HASH"
            problems.append(f"Peer {pid}: file contents differ from the original")
        else:
            file_status = "ok"

        log_path = os.path.join(run_dir, f"log_peer_{pid}.log")
        if os.path.exists(log_path):
            log_problems, downloads = check_peer_log(
                log_path, pid, position, peers, num_pieces, k, is_seed)
            problems.extend(log_problems)
            log_status = "ok" if not log_problems else f"{len(log_problems)} problem(s)"
        else:
            downloads = 0
            log_status = "MISSING"
            problems.append(f"Peer {pid}: log_peer_{pid}.log does not exist")
        rows.append((pid, "seed" if is_seed else "leech", file_status, log_status, downloads))

    if not quiet:
        print(f"{num_pieces} pieces, k={k}")
        print(f"{'peer':>6}  {'role':5}  {'file':10}  {'log':14}  downloads")
        for pid, role, fs, ls, d in rows:
            print(f"{pid:>6}  {role:5}  {fs:10}  {ls:14}  {d}")
        if problems:
            print(f"\n{len(problems)} problem(s):")
            for p in problems[:50]:
                print(f"  - {p}")
            if len(problems) > 50:
                print(f"  ... and {len(problems) - 50} more")
        else:
            print("\nAll checks passed.")
    return problems


def main():
    run_dir = sys.argv[1] if len(sys.argv) > 1 else "."
    sys.exit(1 if verify(run_dir) else 0)


if __name__ == "__main__":
    main()
