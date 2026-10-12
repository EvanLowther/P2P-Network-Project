"""Prepare a working directory for a run.

Reads Common.cfg and PeerInfo.cfg in the working directory, creates every
peer_<ID>/ folder, puts the shared file into each seed's folder (random bytes,
or a copy of --file), and removes old logs and partial files.

Usage:
    python tools/setup_peers.py                  # current directory
    python tools/setup_peers.py --dir runs/x     # another working directory
    python tools/setup_peers.py --file ~/Downloads/TheFile.dat
"""

import argparse
import hashlib
import os
import random
import shutil
import sys

SHA_FILE = "original.sha256"


def parse_common(path):
    """Return Common.cfg as a dict of strings (independent of config.py)."""
    values = {}
    with open(path) as f:
        for line in f:
            parts = line.split()
            if len(parts) >= 2:
                values[parts[0]] = parts[1]
    return values


def parse_peers(path):
    """Return [(peer_id, host, port, has_file)] in file order."""
    peers = []
    with open(path) as f:
        for line in f:
            parts = line.split()
            if len(parts) >= 4:
                peers.append((int(parts[0]), parts[1], int(parts[2]), parts[3] == "1"))
    return peers


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def setup(workdir, source=None, seed=None):
    """Create peer folders and seed files in `workdir`. Return the file's SHA-256."""
    common = parse_common(os.path.join(workdir, "Common.cfg"))
    peers = parse_peers(os.path.join(workdir, "PeerInfo.cfg"))
    file_name = common["FileName"]
    file_size = int(common["FileSize"])

    if source is not None:
        actual = os.path.getsize(source)
        if actual != file_size:
            sys.exit(f"{source} is {actual} bytes but Common.cfg says FileSize {file_size}")
        with open(source, "rb") as f:
            data = f.read()
    else:
        data = random.Random(seed).randbytes(file_size)

    digest = hashlib.sha256(data).hexdigest()
    for peer_id, _host, _port, has_file in peers:
        peer_dir = os.path.join(workdir, f"peer_{peer_id}")
        if os.path.isdir(peer_dir):
            shutil.rmtree(peer_dir)
        os.makedirs(peer_dir)
        if has_file:
            with open(os.path.join(peer_dir, file_name), "wb") as f:
                f.write(data)
        log = os.path.join(workdir, f"log_peer_{peer_id}.log")
        if os.path.exists(log):
            os.remove(log)

    with open(os.path.join(workdir, SHA_FILE), "w") as f:
        f.write(digest + "\n")
    return digest


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", default=".", help="working directory (default: current)")
    ap.add_argument("--file", help="use this file instead of random bytes")
    ap.add_argument("--seed", type=int, help="random seed for reproducible test data")
    args = ap.parse_args()
    digest = setup(args.dir, args.file, args.seed)
    print(f"Peer folders ready in {os.path.abspath(args.dir)} (sha256 {digest[:16]}...)")


if __name__ == "__main__":
    main()
