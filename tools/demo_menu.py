"""Demo console: send one of the files in demo_files/ to local peers, or to peers on other devices.

Needs `pip install rich` (demo tools only). Run: python3 tools/demo_menu.py [--ip THIS_COMPUTERS_IP]
Mode 2 (different devices): other devices run `python3 tools/join.py <this computer's IP>`.
Everything shown comes from the peers' log files or the devices' reports; peerProcess.py is not modified.
"""
import argparse, json, os, random, re, socket, socketserver, subprocess, sys, threading, time
from collections import Counter
from datetime import datetime
from rich import box
from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from setup_peers import setup
from verify_run import verify

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEMO_DIR, PIECE, LOBBY_PORT, MIN_PEERS, MAX_PEERS = os.path.join(ROOT, "demo_files"), 16384, 5999, 3, 10
RUN_LIMIT = 1200     # seconds before a stuck run is stopped (a 20 MB file needs more than 5 minutes on Wi-Fi)
START_GAP = 1.5      # seconds between starting each peer, in PeerInfo.cfg order
console = Console()
DOWNLOADED = re.compile(r"downloaded the piece \d+ from (\d+)\. Now the number of pieces it has is (\d+)")
STATUS = {"waiting": "[dim]○ waiting[/dim]", "running": "[cyan]● connected[/cyan]", "done": "[green]● done[/green]",
          "crashed": "[red]✗ crashed[/red]", "left": "[red]✗ disconnected[/red]"}
size_text = lambda n: f"{n / 1e6:.1f} MB" if n >= 1e6 else f"{n // 1000} KB"
name_text = lambda name: re.sub(r"^\d+[_-]", "", name)  # hide an ordering prefix like "1_"
time_text = lambda s: f"{int(s) // 60} min {int(s) % 60} sec"


def bar_text(pieces, total, width=24):
    full = width * pieces // total
    return f"[green]{'█' * full}[/green][dim]{'░' * (width - full)}[/dim]"


def read_log(run_dir, pid):
    """(pieces so far, {sender: count}, log exists) for one peer, from its log file."""
    log = os.path.join(run_dir, f"log_peer_{pid}.log")
    if not os.path.exists(log):
        return 0, {}, False
    got = DOWNLOADED.findall(open(log).read())
    return max([0] + [int(g[1]) for g in got]), dict(Counter(g[0] for g in got)), True


def lan_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def ask(prompt, valid):
    while True:
        choice = input(prompt).strip()
        if choice.isdigit() and int(choice) in valid:
            return int(choice)
        print("  Invalid option. Try again.")


def banner(text):
    console.print(Panel(text, box=box.DOUBLE, width=56 if len(text) < 50 else 72, style="bold"))


# ---------------------------------------------------------------- devices joining over the network

class Lobby(socketserver.ThreadingTCPServer):
    """Accepts devices running tools/join.py and keeps the latest state each one reported."""
    allow_reuse_address = daemon_threads = True

    def __init__(self):
        super().__init__(("", LOBBY_PORT), Device)
        self.devices, self.closed, self.lock = {}, False, threading.Lock()
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def send(self, msg):
        for pid in list(self.devices):
            self.send_to(pid, msg)

    def send_to(self, pid, msg):
        try:
            self.devices[pid]["sock"].sendall((json.dumps(msg) + "\n").encode())
        except OSError:
            pass


class Device(socketserver.StreamRequestHandler):
    def handle(self):
        lobby, pid = self.server, None
        for line in self.rfile:
            msg = json.loads(line)
            if msg["type"] == "join" and pid is None:
                with lobby.lock:
                    if lobby.closed or len(lobby.devices) >= MAX_PEERS - 1:
                        return self.wfile.write(b'{"type": "full"}\n')
                    pid = 1002 + len(lobby.devices)
                    lobby.devices[pid] = {"ip": self.client_address[0], "sock": self.request,
                                          "state": "waiting", "pieces": 0, "sources": {}}
                self.wfile.write((json.dumps({"type": "welcome", "pid": pid}) + "\n").encode())
            elif msg["type"] == "progress" and pid:
                lobby.devices[pid].update(msg["data"])
        if pid and lobby.devices[pid]["state"] != "done":
            lobby.devices[pid]["state"] = "left"


def wait_for_devices(lobby, ip):
    go = threading.Event()

    def enter():
        while not go.is_set():
            input()
            if len(lobby.devices) + 1 >= MIN_PEERS:
                go.set()

    def screen():
        t = Table(box=box.SIMPLE_HEAD, pad_edge=False, header_style="bold")
        for col in ("PEER", "ROLE", "DEVICE", "STATUS"):
            t.add_column(col)
        t.add_row("1001", "seed", "this computer", "[green]● ready[/green]")
        for pid, d in sorted(lobby.devices.items()):
            t.add_row(str(pid), "leech", d["ip"], "[green]● joined[/green]")
        if len(lobby.devices) < MAX_PEERS - 1:
            t.add_row(str(1002 + len(lobby.devices)), "leech", "—", "[dim]○ waiting[/dim]")
        return Group(Panel("LOBBY · waiting for devices", box=box.DOUBLE, width=56, style="bold"),
                     f"  On each device, in the project folder, run:\n      python3 tools/join.py {ip}\n", t,
                     f"  {len(lobby.devices) + 1} of {MAX_PEERS} joined · Press Enter to start ({MIN_PEERS} peers minimum)")

    threading.Thread(target=enter, daemon=True).start()
    with Live(console=console, refresh_per_second=4) as live:
        while not go.is_set():
            live.update(screen())
            time.sleep(0.25)
    lobby.closed = True


# ---------------------------------------------------------------- one transfer

def table(ids, total, run_dir, procs, remote):
    """One row per peer: this computer's peers are read from their logs, other devices from their reports."""
    t = Table(box=box.SIMPLE_HEAD, pad_edge=False, header_style="bold")
    for col in ("PEER", "ROLE", "STATUS", "PROGRESS"):
        t.add_column(col)
    t.add_column("PIECES", justify="right")
    t.add_column("PIECES FROM PEER")
    rows, done = [], 0
    for i, pid in enumerate(ids):
        if pid in remote:
            state, pieces, sources = remote[pid]["state"], remote[pid]["pieces"], remote[pid]["sources"]
        else:
            pieces, sources, seen = read_log(run_dir, pid)
            code = procs[pid].poll() if pid in procs else None
            state = ("done" if code == 0 else "crashed") if code is not None else "running" if seen else "waiting"
        if i == 0 or state == "done":  # the seed, or a peer that finished, has every piece
            pieces = total
        rows.append((str(pid), "seed" if i == 0 else "leech", STATUS[state], pieces, f"{pieces}/{total}",
                     "—" if i == 0 else "   ".join(f"{k}: {v}" for k, v in sorted(sources.items()))))
        done += pieces
    # On a narrow window, shrink the bar so the list of senders is never cut off.
    bar = max(6, min(24, console.width - max(16, *(len(r[5]) for r in rows)) - 44))
    for r in rows:
        t.add_row(r[0], r[1], r[2], bar_text(r[3], total, bar), r[4], r[5])
    return t, 100 * done // (len(ids) * total)


def run(source, ids, hosts, lobby=None):
    name, size = os.path.basename(source), os.path.getsize(source)
    run_dir = os.path.join(ROOT, "runs", datetime.now().strftime("demo-%Y%m%d-%H%M%S"))
    os.makedirs(run_dir)
    port, total, stored = random.randint(20000, 40000), -(-size // PIECE), name.replace(" ", "_")
    common = ("NumberOfPreferredNeighbors 2\nUnchokingInterval 2\nOptimisticUnchokingInterval 4\n"
              f"FileName {stored}\nFileSize {size}\nPieceSize {PIECE}\n")
    peers = "".join(f"{pid} {host} {port + i} {int(i == 0)}\n" for i, (pid, host) in enumerate(zip(ids, hosts)))
    for fname, text in (("Common.cfg", common), ("PeerInfo.cfg", peers)):
        open(os.path.join(run_dir, fname), "w").write(text)
    digest = setup(run_dir, source=source)

    # Rubric 1a: show the generated config files before any peer starts.
    banner("CONFIGURATION FOR THIS RUN")
    console.print(Panel(common.strip(), title="Common.cfg", width=56))
    console.print(Panel(peers.strip(), title="PeerInfo.cfg  (id  host  port  hasFile)", width=56))
    input("  Press Enter to start the peers ")

    remote = lobby.devices if lobby else {}
    mine = [pid for pid in ids if pid not in remote]  # peers started on this computer
    for d in remote.values():
        d.update(state="waiting", pieces=0, sources={})
    start_msg = {"type": "start", "common": common, "peers": peers, "digest": digest, "name": stored,
                 "label": name_text(name), "size": size, "total": total}
    procs, started, start = {}, 0, time.monotonic()

    def start_next():
        """Rubric 1b: start every peer (local or remote) in PeerInfo.cfg order, START_GAP seconds apart,
        so each one connects only to peers that are already running."""
        pid = ids[started]
        if pid in remote:
            lobby.send_to(pid, start_msg)
        else:
            procs[pid] = subprocess.Popen(
                [sys.executable, "-u", os.path.join(ROOT, "peerProcess.py"), str(pid)], cwd=run_dir,
                stdout=open(os.path.join(run_dir, f"stdout_{pid}.txt"), "w"), stderr=subprocess.STDOUT)

    def frame():
        t, pct = table(ids, total, run_dir, procs, remote)
        head = f"Sending {name_text(name)} · {size_text(size)} · {total} pieces    elapsed {time_text(time.monotonic() - start)}"
        return Group(Panel(head, box=box.DOUBLE, width=72), t, f"  Overall {pct}%")

    try:
        with Live(console=console, refresh_per_second=4, vertical_overflow="visible") as live:
            while time.monotonic() - start < RUN_LIMIT:
                if started < len(ids) and time.monotonic() - start >= START_GAP * started:
                    start_next()
                    started += 1
                live.update(frame())
                if started == len(ids) and all(p.poll() is not None for p in procs.values()) \
                        and all(d["state"] in ("done", "crashed", "left") for d in remote.values()):
                    break
                time.sleep(0.25)
            live.update(frame())  # final frame: every bar full and every peer done
    finally:
        for p in procs.values():
            p.kill()
    bad = [p for p, d in remote.items() if d["state"] != "done"] + [p for p, pr in procs.items() if pr.returncode]
    problems = bad if remote else verify(run_dir, quiet=True)
    timed_out = time.monotonic() - start >= RUN_LIMIT
    console.print(f"\n  {'Transfer FAILED. See logs in' if problems else 'Every peer has an identical copy.  Saved in'} "
                  f"{os.path.relpath(run_dir, ROOT)}/"
                  + (f"\n  [red]Stopped after {RUN_LIMIT} s (RUN_LIMIT); raise it for bigger files.[/red]" if timed_out else "")
                  + "\n")
    input("  Press Enter to return to the menu")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ip", help="this computer's IP for mode 2 (default: auto-detected)")
    args = ap.parse_args()
    files = [f for f in sorted(os.listdir(DEMO_DIR)) if not f.startswith(".")][:4] if os.path.isdir(DEMO_DIR) else []
    if not files:
        sys.exit(f"Put up to 4 files in {DEMO_DIR} and try again.")
    lobby = None
    try:
        banner("P2P FILE SHARING · DEMO CONSOLE")
        console.print("  Select a mode\n  " + "─" * 50 + "\n   1.  Local test           all peers on this computer"
                      "\n   2.  Different devices    peers join over the network\n   3.  Shut down\n  " + "─" * 50 + "\n")
        mode = ask("  Select Option 1-3 > ", {1, 2, 3})
        if mode == 1:
            n = ask(f"  How many peers? ({MIN_PEERS}-{MAX_PEERS}) > ", set(range(MIN_PEERS, MAX_PEERS + 1)))
            ids, hosts = [1001 + i for i in range(n)], ["localhost"] * n
        elif mode == 2:
            ip, lobby = args.ip or lan_ip(), Lobby()
            wait_for_devices(lobby, ip)
            ids = [1001] + sorted(lobby.devices)
            hosts = [ip] + [lobby.devices[pid]["ip"] for pid in ids[1:]]
            # Extra peers on this computer: with k=2, choking only shows when there are 4+ peers, and
            # their logs (request/have/interested sent) stay here.
            room = MAX_PEERS - len(ids)
            extra = ask(f"  Extra peers to run on this computer? (0-{room}, 2 recommended) > ", set(range(room + 1)))
            ids += [ids[-1] + 1 + i for i in range(extra)]
            hosts += [ip] * extra
        while mode != 3:
            banner("P2P FILE SHARING · DEMO CONSOLE")
            console.print(f"  [green]●[/green] Server started          peers: {len(ids)}          seed: 1001\n")
            console.print("  Select a file to send\n  " + "─" * 50)
            for i, f in enumerate(files, 1):
                size = os.path.getsize(os.path.join(DEMO_DIR, f))
                console.print(f"   {i}.  {name_text(f):<12}{size_text(size):>8}  {-(-size // PIECE):>5} pieces")
            console.print("   5.  Shut down\n  " + "─" * 50 + "\n")
            choice = ask("  Select Option 1-5 > ", set(range(1, len(files) + 1)) | {5})
            if choice == 5:
                break
            run(os.path.join(DEMO_DIR, files[choice - 1]), ids, hosts, lobby)
    except (EOFError, KeyboardInterrupt):
        pass
    if lobby:
        lobby.send({"type": "bye"})
    console.print("  Shutting down.")


if __name__ == "__main__":
    main()
