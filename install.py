#!/usr/bin/env python3
"""Sets up Openclaw Jobs. Safe to run again: it keeps your settings.

    ./install.py --check    what is missing on this computer
    ./install.py            set it up
"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent
HOME = Path.home()
UNITS = HOME / ".config/systemd/user"
MODEL = "qwen3.5:4b"

# program: how to get it
PROGRAMS = {
    "ollama": "https://ollama.com/download",
}
OPTIONAL = {}
FOLDERS = [HOME / ".local/bin", Path("/snap/bin"), Path("/home/linuxbrew/.linuxbrew/bin")]

todo = []   # what the person still has to do


def find(name):
    names = [name, "brave", "brave-browser-stable"] if name == "brave-browser" else [name]
    path = os.pathsep.join([os.environ.get("PATH", ""), *map(str, FOLDERS)])
    return next((p for p in (shutil.which(n, path=path) for n in names) if p), None)


def check():
    missing = []
    for group, needed in ((PROGRAMS, True), (OPTIONAL, False)):
        for name, how in group.items():
            if not find(name):
                print(f"  {'missing' if needed else 'optional'}: {name:14} {how}")
                missing += [name] if needed else []
    if find("ollama"):
        have = subprocess.run([find("ollama"), "list"], capture_output=True, text=True).stdout
        if MODEL not in have:
            print(f"  missing: the local model   ollama pull {MODEL}   (about 3.3 GB)")
            missing.append(MODEL)
    if not missing:
        print("  Everything needed is installed.")
    return missing


def run(*args, **kw):
    done = subprocess.run([str(a) for a in args], text=True, **kw)
    if done.returncode:
        sys.exit(f"\nStopped: this step failed: {' '.join(map(str, args[:4]))} ...\n{done.stderr or ''}")
    return done


def example(target, source, private=False):
    """Make a settings file from its example. Returns True when the file is new."""
    if target.exists():
        return False
    target.parent.mkdir(mode=0o700 if private else 0o755, parents=True, exist_ok=True)
    shutil.copy(source, target)
    if private:
        target.chmod(0o600)
    return True


def venv(folder, *packages):
    python = folder / ".venv/bin/python"
    if not python.exists():
        done = subprocess.run([sys.executable, "-m", "venv", folder / ".venv"])
        if done.returncode:
            sys.exit("Python could not make its own environment. Run: sudo apt install python3-venv")
    run(python, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--upgrade", *packages)
    return python


def unit(name, text):
    UNITS.mkdir(parents=True, exist_ok=True)
    (UNITS / name).write_text(text)


def timer(name, what, folder, commands, at):
    lines = "\n".join("ExecStart=" + " ".join(f'"{c}"' for c in map(str, command)) for command in commands)
    unit(f"{name}.service", f"[Unit]\nDescription={what}\n\n[Service]\nType=oneshot\nWorkingDirectory={folder}\n{lines}\n")
    unit(f"{name}.timer", f"[Unit]\nDescription={what}, every day at {at}\n\n[Timer]\nOnCalendar=*-*-* {at}:00\n"
                          "Persistent=true\n\n[Install]\nWantedBy=timers.target\n")


def start(*names):
    run("systemctl", "--user", "daemon-reload")
    run("systemctl", "--user", "enable", "--now", *names)


def jobs(services):
    python = venv(REPO, "-r", REPO / "requirements.txt")
    example(REPO / "config.json", REPO / "config.example.json", private=True)
    example(REPO / ".env", REPO / ".env.example", private=True)
    if '"EXAMPLE' in (REPO / "config.json").read_text():
        todo.append("Replace the example people in config.json with yourself (see README.md), "
                    "then run ./install.py again to start the daily search")
        return
    if services:
        timer("openclaw-jobs", "Openclaw job search", REPO, [[python, "-u", "run.py"]], "06:00")
        start("openclaw-jobs.timer")
        todo.append("First search now: systemctl --user start openclaw-jobs.service")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--check", action="store_true", help="only list what is missing")
    p.add_argument("--no-services", action="store_true", help="do not add the daily timer")
    a = p.parse_args()
    if sys.version_info < (3, 10):
        sys.exit("Python 3.10 or newer is needed.")
    print("Checking programs:")
    missing = check()
    if a.check:
        return
    if missing:
        sys.exit("\nInstall what is missing, then run this again.")
    print("Setting up ...")
    jobs(not a.no_services)
    print("\nDone. Left for you:" if todo else "\nDone.")
    for n, line in enumerate(todo, 1):
        print(f"  {n}. {line}")


if __name__ == "__main__":
    main()
