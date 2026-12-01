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


# ---------------------------------------------------------------- rubric evidence file

TIMESTAMP = re.compile(r"(\d{1,2}):(\d{2}):(\d{2}(?:\.\d+)?)")


def write_rubric_report(run_dir):
    """Writes rubric_evidence.txt in run_dir: for each rubric item, the log lines that show it.
    Returns (path, items found, total items)."""
    common = dict(l.split() for l in open(os.path.join(run_dir, "Common.cfg")) if len(l.split()) == 2)
    order = [l.split()[0] for l in open(os.path.join(run_dir, "PeerInfo.cfg")) if l.strip()]
    logs = {pid: open(path).read().splitlines() for pid in order
            for path in [os.path.join(run_dir, f"log_peer_{pid}.log")] if os.path.exists(path)}
    k, p, m = common["NumberOfPreferredNeighbors"], common["UnchokingInterval"], common["OptimisticUnchokingInterval"]
    seed_first, leech_first = order, order[1:] + order[:1]

    def gaps(lines):  # seconds between consecutive log lines
        t = [int(a) * 3600 + int(b) * 60 + float(c) for x in lines for a, b, c in TIMESTAMP.findall(x)[:1]]
        return [round(y - x, 1) for x, y in zip(t, t[1:])][:8]

    def connections_ok():
        bad = [f"{peer} connected to {sorted(made)}, expected {order[:i]}" for i, peer in enumerate(order)
               if peer in logs for made in [set(re.findall(r"makes a connection to Peer (\d+)", "\n".join(logs[peer])))]
               if made != set(order[:i])]
        return "Check: every peer connected to all peers started before it." if not bad else "Check FAILED: " + "; ".join(bad)

    def handshake_first():
        late = []
        for peer, log in logs.items():
            first = {}
            for line in log:
                to = re.search(r"\[SEND\].* to (?:Peer )?(\d+)", line)
                if to and to[1] not in first:
                    first[to[1]] = line
            late += [f"{peer}->{o}" for o, line in first.items() if "handshake" not in line.lower()]
        return ("Check: on every connection the handshake was sent before any other message." if not late
                else "Check FAILED: handshake was not first for " + ", ".join(late))

    def choke_rounds(pid):
        rounds = [l for l in logs[pid] if "preferred neighbors" in l]
        most = max([len(re.findall(r"\b\d{4}\b", l.split("neighbors", 1)[1])) for l in rounds] or [0])
        return (f"Check: {len(rounds)} rounds, at most {most} neighbors per round (k = {k}), "
                f"seconds between rounds {gaps(rounds)} (p = {p}).")

    def optimistic_rounds(pid):
        rounds = [l for l in logs[pid] if "optimistically unchoked neighbor" in l]
        return f"Check: {len(rounds)} rounds, seconds between rounds {gaps(rounds)} (m = {m})."

    def finished():
        done = [peer for peer, log in logs.items() if any("complete file" in l for l in log)]
        crashed = [os.path.basename(f) for f in os.listdir(run_dir)
                   if f.startswith("stdout_") and "Traceback" in open(os.path.join(run_dir, f)).read()]
        return (f"Check: peers with the complete file: {', '.join(done)}. "
                + ("No errors in any peer's output." if not crashed else "ERRORS in " + ", ".join(crashed)))

    items = [  # (rubric, description, logs to search in order, pattern, lines to show, extra check)
        ("1a", "Reads Common.cfg and PeerInfo.cfg and sets the variables and bitfield", leech_first, r"\[CONFIG\]", 4, None),
        ("1b", "Each peer makes TCP connections to all peers started before it", order[2:] + order,
         r"makes a connection to|is connected from", 6, connections_ok),
        ("2a", "Handshake sent and received before any other message", leech_first, r"handshake", 4, handshake_first),
        ("2b", "Bitfield messages exchanged", leech_first, r"\[(SEND|RECV)\] bitfield", 4, None),
        ("2c", "Sends 'interested' / 'not interested' after the bitfield", leech_first, r"\[SEND\] (not )?interested", 3, None),
        ("2d", f"Sends unchoke/choke to k={k} preferred neighbors every p={p} seconds", seed_first,
         r"preferred neighbors|\[SEND\] (un)?choke", 10, choke_rounds),
        ("2e", f"Sets an optimistically unchoked neighbor every m={m} seconds", seed_first,
         r"optimistically unchoked neighbor", 5, optimistic_rounds),
        ("3a", "Sends 'request'", leech_first, r"\[SEND\] request", 3, None),
        ("3b", "Sends 'have'", leech_first, r"\[SEND\] have", 3, None),
        ("3c", "Sends 'not interested'", seed_first, r"\[SEND\] not interested", 3, None),
        ("3d", "Sends 'interested'", leech_first, r"\[SEND\] interested", 3, None),
        ("3e", "Sends 'piece'", seed_first, r"\[SEND\] piece", 3, None),
        ("3f", "Receives 'have' and updates that peer's bitfield", leech_first,
         r"received the 'have' message|\[BITFIELD\] updated", 4, None),
        ("1c/4", "Every peer gets the complete file, then all peers stop on their own", leech_first,
         r"complete file|\[DONE\]|\[SHUTDOWN\]", 4, finished),
    ]

    out = [f"RUBRIC EVIDENCE  ·  {os.path.basename(run_dir)}",
           f"Peers: {', '.join(order)}  ·  logs on this computer: {', '.join(logs)}",
           f"Common.cfg: k={k}, p={p}s, m={m}s, FileName={common['FileName']}, "
           f"FileSize={common['FileSize']}, PieceSize={common['PieceSize']}", ""]
    found = 0
    for code, desc, search, pattern, n, check in items:
        out.append(f"===== {code}  {desc} " + "=" * max(3, 70 - len(desc)))
        rx = re.compile(pattern, re.IGNORECASE)
        pid, hits = next(((pid, h) for pid in search for h in [[l for l in logs.get(pid, []) if rx.search(l)]] if h),
                         (None, []))
        if hits:
            found += 1
            out.append(f"From log_peer_{pid}.log:")
            out += ["    " + line for line in hits[:n]]
            if check:
                out.append(check(pid) if check in (choke_rounds, optimistic_rounds) else check())
        else:
            out.append("NOT FOUND in any log on this computer.")
        out.append("")
    out.append(f"Evidence found for {found} of {len(items)} rubric items.")

    path = os.path.join(run_dir, "rubric_evidence.txt")
    open(path, "w").write("\n".join(out) + "\n")
    return path, found, len(items)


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
    report, found, total_items = write_rubric_report(run_dir)
    console.print(f"  Rubric evidence ({found} of {total_items} items found): {os.path.relpath(report, ROOT)}\n")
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
            # their logs (request/have/interested sent) stay here for the rubric walkthrough.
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
