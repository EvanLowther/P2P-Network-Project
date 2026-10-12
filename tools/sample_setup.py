"""Unpack an official Canvas sample zip into a runnable working directory.

The sample zips use folder names like 1001/ (the spec wants peer_1001/) and
put every peer on port 6001 on old CISE hostnames. This script extracts a copy
into runs/, renames the folders, and rewrites PeerInfo.cfg to localhost with
one port per peer. Common.cfg is copied unchanged. The zip is never modified.

Usage:
    python tools/sample_setup.py small                 # samples/project_config_file_small.zip
    python tools/sample_setup.py large --run-dir runs/large
    python tools/sample_setup.py ~/path/to/some_sample.zip --base-port 25000
"""

import argparse
import os
import random
import shutil
import sys
import zipfile
from datetime import datetime

from setup_peers import SHA_FILE, parse_common, parse_peers, sha256_file

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLES_DIR = os.path.join(ROOT, "samples")
RUNS_DIR = os.path.join(ROOT, "runs")


def resolve_zip(name):
    """Map "small"/"large" to samples/project_config_file_<name>.zip; else treat as a path."""
    if name in ("small", "large"):
        path = os.path.join(SAMPLES_DIR, f"project_config_file_{name}.zip")
    else:
        path = os.path.abspath(os.path.expanduser(name))
    if not os.path.isfile(path):
        sys.exit(
            f"Sample zip not found: {path}\n"
            "Download project_config_file_small.zip and project_config_file_large.zip\n"
            "from Canvas -> Files -> Project and put them (still zipped) in:\n"
            f"  {SAMPLES_DIR}"
        )
    return path


def default_run_dir(zip_path):
    stem = os.path.splitext(os.path.basename(zip_path))[0].replace("project_config_file_", "sample-")
    return os.path.join(RUNS_DIR, f"{stem}-{datetime.now():%Y%m%d-%H%M%S}")


def _fresh_dir(run_dir):
    """Create an empty run_dir. Only ever deletes an old one inside runs/."""
    run_dir = os.path.abspath(run_dir)
    if os.path.exists(run_dir) and os.listdir(run_dir):
        if os.path.commonpath([run_dir, RUNS_DIR]) != RUNS_DIR:
            sys.exit(f"{run_dir} already exists and is not empty; pick another --run-dir")
        shutil.rmtree(run_dir)
    os.makedirs(run_dir, exist_ok=True)
    return run_dir


def _target_path(rel):
    """Map a path inside the sample (e.g. "1001/thefile") to our layout ("peer_1001/thefile")."""
    parts = rel.split("/")
    if parts[0].isdigit():
        parts[0] = f"peer_{parts[0]}"
    return os.path.join(*parts)


def prepare_sample(zip_path, run_dir, base_port):
    """Extract `zip_path` into `run_dir` in our layout. Return the peer list."""
    run_dir = _fresh_dir(run_dir)

    with zipfile.ZipFile(zip_path) as zf:
        members = [
            info for info in zf.infolist()
            if not info.filename.startswith("__MACOSX/")
            and os.path.basename(info.filename.rstrip("/")) != ".DS_Store"
        ]
        cfg = [i.filename for i in members if os.path.basename(i.filename) == "Common.cfg"]
        if len(cfg) != 1:
            sys.exit(f"{zip_path}: expected exactly one Common.cfg, found {len(cfg)}")
        prefix = cfg[0][: -len("Common.cfg")]  # e.g. "project_config_file_small/"

        for info in members:
            name = info.filename
            if name.startswith("/") or ".." in name.split("/"):
                sys.exit(f"{zip_path}: refusing unsafe path {name!r}")
            if info.is_dir() or not name.startswith(prefix):
                continue
            rel = name[len(prefix):]
            if rel == "PeerInfo.cfg":
                continue  # rewritten below
            dest = os.path.join(run_dir, _target_path(rel))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with zf.open(info) as src, open(dest, "wb") as out:
                shutil.copyfileobj(src, out)

        peerinfo = prefix + "PeerInfo.cfg"
        original_peers = zf.read(peerinfo).decode()

    # Rewrite PeerInfo.cfg for localhost: same IDs, order and seed flags.
    tmp = os.path.join(run_dir, "PeerInfo.original.cfg")
    with open(tmp, "w") as f:
        f.write(original_peers)
    peers = parse_peers(tmp)
    os.remove(tmp)
    with open(os.path.join(run_dir, "PeerInfo.cfg"), "w") as f:
        for i, (pid, _host, _port, has_file) in enumerate(peers):
            f.write(f"{pid} localhost {base_port + i} {1 if has_file else 0}\n")

    # Every peer gets a folder; seeds must hold the full file.
    common = parse_common(os.path.join(run_dir, "Common.cfg"))
    file_name, file_size = common["FileName"], int(common["FileSize"])
    digests = set()
    for pid, _host, _port, has_file in peers:
        peer_dir = os.path.join(run_dir, f"peer_{pid}")
        os.makedirs(peer_dir, exist_ok=True)
        if has_file:
            data = os.path.join(peer_dir, file_name)
            if not os.path.isfile(data):
                sys.exit(f"{zip_path}: seed {pid} has no {file_name}")
            if os.path.getsize(data) != file_size:
                sys.exit(f"{zip_path}: seed {pid}'s {file_name} is "
                         f"{os.path.getsize(data)} bytes, Common.cfg says {file_size}")
            digests.add(sha256_file(data))
    if len(digests) != 1:
        sys.exit(f"{zip_path}: seeds must have exactly one identical file (found {len(digests)} versions)")
    with open(os.path.join(run_dir, SHA_FILE), "w") as f:
        f.write(digests.pop() + "\n")
    return peers


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sample", help='"small", "large", or a path to a sample zip')
    ap.add_argument("--run-dir", help="default: runs/sample-<name>-<timestamp>")
    ap.add_argument("--base-port", type=int, default=None, help="default: random port in 20000-40000")
    args = ap.parse_args()

    zip_path = resolve_zip(args.sample)
    run_dir = os.path.abspath(args.run_dir or default_run_dir(zip_path))
    base_port = args.base_port or random.randint(20000, 40000)
    peers = prepare_sample(zip_path, run_dir, base_port)

    seeds = [p[0] for p in peers if p[3]]
    print(f"Ready: {run_dir}")
    print(f"{len(peers)} peers, seeds {seeds}, ports {base_port}-{base_port + len(peers) - 1}\n")
    print("Start each peer in its own terminal, in this order:")
    for pid, *_ in peers:
        print(f'  cd "{run_dir}" && python "{os.path.join(ROOT, "peerProcess.py")}" {pid}')
    print(f'\nThen check the run:\n  python tools/verify_run.py "{run_dir}"')


if __name__ == "__main__":
    main()
