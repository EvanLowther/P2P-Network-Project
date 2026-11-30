"""Demo console: pick one of up to 4 files in demo_files/ and watch it spread across local peers.

Needs `pip install rich` (this tool only). Run: python3 tools/demo_menu.py [--peers N]
Everything shown is read from the peers' log files; peerProcess.py is not modified.
"""
import argparse, os, random, re, subprocess, sys, time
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
DEMO_DIR, PIECE, console = os.path.join(ROOT, "demo_files"), 16384, Console()
DOWNLOADED = re.compile(r"downloaded the piece \d+ from (\d+)\. Now the number of pieces it has is (\d+)")
size_text = lambda n: f"{n / 1e6:.1f} MB" if n >= 1e6 else f"{n // 1000} KB"
name_text = lambda name: re.sub(r"^\d+[_-]", "", name)  # hide an ordering prefix like "1_"
time_text = lambda s: f"{int(s) // 60} min {int(s) % 60} sec"


def menu(files, n):
    console.print(Panel("P2P FILE SHARING · DEMO CONSOLE", box=box.DOUBLE, width=56, style="bold"))
    console.print(f"  [green]●[/green] Server started          peers: {n}          seed: 1001\n")
    console.print("  Select a file to send\n  " + "─" * 50)
    for i, f in enumerate(files, 1):
        size = os.path.getsize(os.path.join(DEMO_DIR, f))
        console.print(f"   {i}.  {name_text(f):<12}{size_text(size):>8}  {-(-size // PIECE):>5} pieces")
    console.print("   5.  Shut down\n  " + "─" * 50 + "\n")
    while True:
        choice = input("  Select Option 1-5 > ").strip()
        if choice.isdigit() and (1 <= int(choice) <= len(files) or choice == "5"):
            return int(choice)
        print("  Invalid option. Try again.")


def table(ids, total, run_dir, procs):
    """One row per peer, read from its log file."""
    t = Table(box=box.SIMPLE_HEAD, pad_edge=False, header_style="bold")
    for col in ("PEER", "ROLE", "STATUS", "PROGRESS"):
        t.add_column(col)
    t.add_column("PIECES", justify="right")
    t.add_column("PIECES FROM PEER")
    done = 0
    for i, pid in enumerate(ids):
        log = os.path.join(run_dir, f"log_peer_{pid}.log")
        text = open(log).read() if os.path.exists(log) else ""
        got = DOWNLOADED.findall(text)
        pieces = total if i == 0 else max([0] + [int(g[1]) for g in got])
        code = procs[pid].poll() if pid in procs else None
        status = ("[red]✗ crashed[/red]" if code else "[green]● done[/green]") if code is not None else \
                 "[cyan]● connected[/cyan]" if text else "[dim]○ waiting[/dim]"
        sources = "—" if i == 0 else "   ".join(f"{k}: {v}" for k, v in sorted(Counter(g[0] for g in got).items()))
        bar = 24 * pieces // total
        t.add_row(str(pid), "seed" if i == 0 else "leech", status,
                  f"[green]{'█' * bar}[/green][dim]{'░' * (24 - bar)}[/dim]", f"{pieces}/{total}", sources)
        done += pieces
    return t, 100 * done // (len(ids) * total)


def run(source, n):
    name, size = os.path.basename(source), os.path.getsize(source)
    run_dir = os.path.join(ROOT, "runs", datetime.now().strftime("demo-%Y%m%d-%H%M%S"))
    os.makedirs(run_dir)
    ids, port, total = [1001 + i for i in range(n)], random.randint(20000, 40000), -(-size // PIECE)
    with open(os.path.join(run_dir, "Common.cfg"), "w") as f:
        f.write(f"NumberOfPreferredNeighbors 2\nUnchokingInterval 2\nOptimisticUnchokingInterval 4\n"
                f"FileName {name.replace(' ', '_')}\nFileSize {size}\nPieceSize {PIECE}\n")
    with open(os.path.join(run_dir, "PeerInfo.cfg"), "w") as f:
        f.writelines(f"{pid} localhost {port + i} {int(i == 0)}\n" for i, pid in enumerate(ids))
    setup(run_dir, source=source)

    procs, start = {}, time.monotonic()

    def frame():
        t, pct = table(ids, total, run_dir, procs)
        head = f"Sending {name_text(name)} · {size_text(size)} · {total} pieces    elapsed {time_text(time.monotonic() - start)}"
        return Group(Panel(head, box=box.DOUBLE, width=72), t, f"  Overall {pct}%")

    try:
        with Live(console=console, refresh_per_second=4) as live:
            while time.monotonic() - start < 300:
                if len(procs) < n and time.monotonic() - start >= 0.5 * len(procs):  # stagger launches
                    pid = ids[len(procs)]
                    procs[pid] = subprocess.Popen(
                        [sys.executable, "-u", os.path.join(ROOT, "peerProcess.py"), str(pid)], cwd=run_dir,
                        stdout=open(os.path.join(run_dir, f"stdout_{pid}.txt"), "w"), stderr=subprocess.STDOUT)
                live.update(frame())
                if len(procs) == n and all(p.poll() is not None for p in procs.values()):
                    break
                time.sleep(0.25)
    finally:
        for p in procs.values():
            p.kill()
    problems = verify(run_dir, quiet=True)
    console.print(f"\n  {'Transfer FAILED. See logs in' if problems else 'Every peer has an identical copy.  Saved in'} "
                  f"{os.path.relpath(run_dir, ROOT)}/\n")
    input("  Press Enter to return to the menu")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--peers", type=int, default=4, help="total peers; the first is the seed")
    n = ap.parse_args().peers
    while True:
        files = [f for f in sorted(os.listdir(DEMO_DIR)) if not f.startswith(".")][:4] if os.path.isdir(DEMO_DIR) else []
        if not files or n < 2:
            sys.exit(f"Put up to 4 files in {DEMO_DIR} (and use --peers 2 or more).")
        try:
            choice = menu(files, n)
            if choice == 5:
                break
            run(os.path.join(DEMO_DIR, files[choice - 1]), n)
        except (EOFError, KeyboardInterrupt):
            break
    console.print("  Shutting down.")


if __name__ == "__main__":
    main()
