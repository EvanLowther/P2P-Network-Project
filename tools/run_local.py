"""Launch N peers on localhost in a fresh run directory and verify the result.

Each run gets its own directory under runs/ with generated Common.cfg,
PeerInfo.cfg, peer folders, logs and each process's stdout/stderr. peerProcess.py
is run from the project root with the run directory as its working directory.

Examples:
    python tools/run_local.py --peers 3
    python tools/run_local.py --peers 6 --seeds 2 --file-size 2000000
    python tools/run_local.py --peers 6 --file-size 20971527 --piece-size 16384   # demo-sized
    python tools/run_local.py --peers 4 --file-size 1000                          # smaller than one piece
    python tools/run_local.py --sample small    # official Canvas sample (see samples/README.md)
    python tools/run_local.py --sample large

With --sample, the peers, seeds, file and k/p/m all come from the sample zip;
--peers, --seeds, --file-size, --piece-size, --k, --p and --m are ignored.
"""

import argparse
import os
import random
import subprocess
import sys
import time
from datetime import datetime

from sample_setup import default_run_dir, prepare_sample, resolve_zip
from setup_peers import setup
from verify_run import verify

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def write_configs(run_dir, args, peer_ids, seed_ids):
    with open(os.path.join(run_dir, "Common.cfg"), "w") as f:
        f.write(f"NumberOfPreferredNeighbors {args.k}\n")
        f.write(f"UnchokingInterval {args.p}\n")
        f.write(f"OptimisticUnchokingInterval {args.m}\n")
        f.write("FileName TheFile.dat\n")
        f.write(f"FileSize {args.file_size}\n")
        f.write(f"PieceSize {args.piece_size}\n")
    with open(os.path.join(run_dir, "PeerInfo.cfg"), "w") as f:
        for i, pid in enumerate(peer_ids):
            f.write(f"{pid} localhost {args.base_port + i} {1 if pid in seed_ids else 0}\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--peers", type=int, default=3)
    ap.add_argument("--seeds", type=int, default=1, help="how many peers start with the file")
    ap.add_argument("--seed-ids", help="comma-separated IDs of the seeds (default: the first --seeds peers)")
    ap.add_argument("--file-size", type=int, default=1_000_000)
    ap.add_argument("--piece-size", type=int, default=32768)
    ap.add_argument("--k", type=int, default=2)
    ap.add_argument("--p", type=int, default=2)
    ap.add_argument("--m", type=int, default=4)
    ap.add_argument("--base-port", type=int, default=None, help="default: random port in 20000-40000")
    ap.add_argument("--delay", type=float, default=0.5, help="seconds between peer launches")
    ap.add_argument("--shuffle", action="store_true", help="start peers in random order")
    ap.add_argument("--timeout", type=float, default=None, help="seconds (default: 120, or 600 with --sample)")
    ap.add_argument("--run-dir", help="default: runs/<timestamp>")
    ap.add_argument("--sample", help='official sample to run: "small", "large", or a path to a sample zip')
    args = ap.parse_args()

    if args.base_port is None:
        args.base_port = random.randint(20000, 40000)

    if args.sample:
        zip_path = resolve_zip(args.sample)
        run_dir = args.run_dir or default_run_dir(zip_path)
        peers = prepare_sample(zip_path, run_dir, args.base_port)
        peer_ids = [p[0] for p in peers]
        seed_ids = {p[0] for p in peers if p[3]}
        timeout_default = 600
    else:
        peer_ids = [1001 + i for i in range(args.peers)]
        if args.seed_ids:
            seed_ids = {int(x) for x in args.seed_ids.split(",")}
        else:
            seed_ids = set(peer_ids[:args.seeds])
        run_dir = args.run_dir or os.path.join(ROOT, "runs", datetime.now().strftime("%Y%m%d-%H%M%S"))
        os.makedirs(run_dir, exist_ok=True)
        write_configs(run_dir, args, peer_ids, seed_ids)
        setup(run_dir, seed=0)
        timeout_default = 120
    if args.timeout is None:
        args.timeout = timeout_default
    print(f"Run dir: {run_dir}")
    print(f"Peers {peer_ids[0]}..{peer_ids[-1]}, seeds {sorted(seed_ids)}, ports from {args.base_port}")

    order = list(peer_ids)
    if args.shuffle:
        random.shuffle(order)
    procs = {}
    outputs = []
    script = os.path.join(ROOT, "peerProcess.py")
    start = time.monotonic()
    try:
        for pid in order:
            out = open(os.path.join(run_dir, f"stdout_{pid}.txt"), "w")
            outputs.append(out)
            procs[pid] = subprocess.Popen(
                [sys.executable, "-u", script, str(pid)],
                cwd=run_dir, stdout=out, stderr=subprocess.STDOUT)
            time.sleep(args.delay)

        deadline = start + args.timeout
        while time.monotonic() < deadline and any(p.poll() is None for p in procs.values()):
            time.sleep(0.2)
    finally:
        hung = [pid for pid, p in procs.items() if p.poll() is None]
        for pid in hung:
            procs[pid].kill()
        for pid in hung:
            procs[pid].wait()
        for out in outputs:
            out.close()

    elapsed = time.monotonic() - start
    print(f"Finished in {elapsed:.1f}s")
    process_ok = True
    for pid in peer_ids:
        if pid in hung:
            print(f"  {pid}: KILLED after {args.timeout:.0f}s timeout (did not terminate)")
            process_ok = False
        elif procs[pid].returncode != 0:
            print(f"  {pid}: exit code {procs[pid].returncode} (see stdout_{pid}.txt)")
            process_ok = False

    problems = verify(run_dir)
    sys.exit(0 if process_ok and not problems else 1)


if __name__ == "__main__":
    main()
