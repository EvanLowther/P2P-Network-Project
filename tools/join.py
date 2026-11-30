"""Join a demo console that is running in "Different devices" mode.

Needs `pip install rich`. Run from the project folder: python3 tools/join.py <main computer's IP>
This device runs a real peerProcess.py, shows its own progress, and opens the file when it is complete.
"""
import argparse, hashlib, json, os, socket, subprocess, sys, time
from datetime import datetime
from rich import box
from rich.console import Group
from rich.live import Live
from rich.panel import Panel
from demo_menu import LOBBY_PORT, ROOT, bar_text, console, read_log, size_text, time_text


def open_file(path):
    try:
        if sys.platform == "darwin":
            subprocess.run(["open", path])
        elif sys.platform == "win32":
            os.startfile(path)
        else:
            subprocess.run(["xdg-open", path])
    except OSError:
        pass


def receive(msg, pid, host, send, no_open):
    """One transfer: start our peer, show progress, report it to the main computer, open the file."""
    run_dir = os.path.join(ROOT, "runs", f"join-{pid}-{datetime.now():%H%M%S}")
    os.makedirs(run_dir)
    for fname, text in (("Common.cfg", msg["common"]), ("PeerInfo.cfg", msg["peers"])):
        open(os.path.join(run_dir, fname), "w").write(text)
    total, start = msg["total"], time.monotonic()
    proc = subprocess.Popen([sys.executable, "-u", os.path.join(ROOT, "peerProcess.py"), str(pid)], cwd=run_dir,
                            stdout=open(os.path.join(run_dir, "stdout.txt"), "w"), stderr=subprocess.STDOUT)

    def frame(pieces, sources, note=""):
        lines = [Panel(f"P2P PEER {pid}", box=box.DOUBLE, width=56, style="bold"),
                 f"  [cyan]● Connected to seed 1001[/cyan] ({host})      peers: {msg['peers'].count(chr(10))}\n",
                 f"  Receiving {msg['label']} · {size_text(msg['size'])}",
                 f"  {bar_text(pieces, total)}   {pieces}/{total} pieces   {100 * pieces // total}%\n"]
        if sources:
            lines.append("  Pieces from each peer:")
            lines += [f"      peer {k}: {v} pieces" for k, v in sorted(sources.items())]
        return Group(*lines, note)

    def report(state, pieces, sources):
        try:
            send({"type": "progress", "data": {"state": state, "pieces": pieces, "sources": sources}})
        except OSError:
            pass

    with Live(console=console, refresh_per_second=4, vertical_overflow="visible") as live:
        while proc.poll() is None:
            pieces, sources, _ = read_log(run_dir, pid)
            report("running", pieces, sources)
            live.update(frame(pieces, sources))
            time.sleep(0.5)
        path = os.path.join(run_dir, f"peer_{pid}", msg["name"])
        ok = proc.returncode == 0 and hashlib.sha256(open(path, "rb").read()).hexdigest() == msg["digest"]
        _, sources, _ = read_log(run_dir, pid)
        pieces = total if ok else read_log(run_dir, pid)[0]
        report("done" if ok else "crashed", pieces, sources)
        note = (f"\n  Download complete · {time_text(time.monotonic() - start)}\n  Opening {msg['label']} ..." if ok
                else f"\n  Transfer failed. See {run_dir}/stdout.txt")
        live.update(frame(pieces, sources, note))
    if ok and not no_open:
        open_file(path)
    console.print("\n  Waiting for the host to start the next transfer...")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("host", help="IP address shown on the main computer's lobby screen")
    ap.add_argument("--no-open", action="store_true", help="do not open the file when it finishes")
    args = ap.parse_args()
    try:
        sock = socket.create_connection((args.host, LOBBY_PORT), timeout=5)
    except OSError as e:
        sys.exit(f"Could not reach the main computer at {args.host}:{LOBBY_PORT} ({e}). "
                 "Same network? Is its lobby open?")
    sock.settimeout(None)
    reader = sock.makefile("r")
    send = lambda m: sock.sendall((json.dumps(m) + "\n").encode())
    send({"type": "join"})
    welcome = json.loads(reader.readline() or "{}")
    if welcome.get("type") != "welcome":
        sys.exit("The main computer is full or has already started. Try again later.")
    pid = welcome["pid"]
    console.print(f"  [green]●[/green] Connected to seed {args.host} as peer {pid}\n  Waiting for the host to start...")
    try:
        for line in reader:
            msg = json.loads(line)
            if msg["type"] == "bye":
                break
            if msg["type"] == "start":
                receive(msg, pid, args.host, send, args.no_open)
    except KeyboardInterrupt:
        pass
    console.print("  Disconnected.")


if __name__ == "__main__":
    main()
