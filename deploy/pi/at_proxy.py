#!/usr/bin/env python3
"""Expose a Jio ODU modem AT port (/dev/smd11) as a local PTY over SSH.

The ODU's AT port is shared with its own periodic `atcli` polling. Keeping a
persistent reader attached to the raw serial device would steal those replies.
This proxy instead answers each AT command written to a local PTY by running
one locked `atcli` invocation on the ODU over SSH and returning its output.

Environment:
  ODU_HOST       ODU LAN address (default: 192.168.225.1)
  ODU_USER       SSH user on the ODU (default: root)
  ODU_ASKPASS    askpass helper path (default: <script-dir>/askpass.sh)
  ODU_SSH_PORT   SSH port (default: 22)
  ODU_AT_LOCK    remote lock file (default: /var/lock/scm_atcli_lock)
  ODU_AT_TIMEOUT remote `timeout` seconds for atcli (default: 10)

The PTY appears as `<script-dir>/ttyODU`; container configs mount it at
`/dev/ttyODU`.
"""
import os
import pty
import select
import shlex
import subprocess
import threading
import time
import tty
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
PTY_LINK = BASE_DIR / "ttyODU"
LOG_DIR = BASE_DIR / "logs"
LOG_FILE = LOG_DIR / "at_proxy.log"

ODU_HOST = os.environ.get("ODU_HOST", "192.168.225.1")
ODU_USER = os.environ.get("ODU_USER", "root")
ODU_PORT = os.environ.get("ODU_SSH_PORT", "22")
ODU_ASKPASS = os.environ.get("ODU_ASKPASS", str(BASE_DIR / "askpass.sh"))
ODU_AT_LOCK = os.environ.get("ODU_AT_LOCK", "/var/lock/scm_atcli_lock")
ODU_AT_TIMEOUT = int(os.environ.get("ODU_AT_TIMEOUT", "10"))

SSH_OPTS = [
    "-T",
    "-p", ODU_PORT,
    "-o", "StrictHostKeyChecking=no",
    "-o", "UserKnownHostsFile=/dev/null",
    "-o", "PubkeyAuthentication=no",
    "-o", "PreferredAuthentications=password",
    "-o", "NumberOfPasswordPrompts=1",
    "-o", "ConnectTimeout=10",
    "-o", "LogLevel=ERROR",
]

log_lock = threading.Lock()


def log(msg: str) -> None:
    line = f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} {msg}\n"
    with log_lock:
        try:
            LOG_DIR.mkdir(parents=True, exist_ok=True)
            with LOG_FILE.open("a") as f:
                f.write(line)
        except OSError:
            pass


def run_at(cmd: str) -> bytes:
    """Run one AT command through the ODU's locked atcli wrapper."""
    if not os.path.exists(ODU_ASKPASS):
        log(f"askpass helper missing: {ODU_ASKPASS}")
    remote = (
        f"flock -x {shlex.quote(ODU_AT_LOCK)} "
        f"timeout -s SIGKILL {ODU_AT_TIMEOUT} atcli {shlex.quote(cmd)}"
    )
    env = os.environ.copy()
    env.update({
        "SSH_ASKPASS": ODU_ASKPASS,
        "SSH_ASKPASS_REQUIRE": "force",
        "DISPLAY": ":0",
    })
    # AKA APDUs can take several seconds in the modem; normal commands must
    # answer inside gsm-sip-bridge's 5 s AT timeout.
    budget = 18.0 if cmd.upper().startswith("AT+CSIM=") else 4.5
    try:
        cp = subprocess.run(
            ["ssh", *SSH_OPTS, f"{ODU_USER}@{ODU_HOST}", remote],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            timeout=budget,
        )
        out, err, rc = cp.stdout, cp.stderr, cp.returncode
    except subprocess.TimeoutExpired:
        out, err, rc = b"", b"timeout", 124
    log(f"cmd={cmd!r} rc={rc} out={out!r} err={err!r}")
    if not out or (b"OK" not in out and b"ERROR" not in out):
        out = (out + b"\r\nERROR\r\n") if out else b"ERROR\r\n"
    return out


def main() -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    master, slave = pty.openpty()
    tty.setraw(slave)
    slave_name = os.ttyname(slave)
    try:
        PTY_LINK.unlink()
    except FileNotFoundError:
        pass
    PTY_LINK.symlink_to(slave_name)
    log(f"proxy ready {PTY_LINK} -> {slave_name}; ODU={ODU_USER}@{ODU_HOST}")

    os.set_blocking(master, False)
    buf = b""
    while True:
        r, _, _ = select.select([master], [], [], 0.5)
        if not r:
            continue
        try:
            data = os.read(master, 4096)
        except BlockingIOError:
            continue
        except OSError as e:
            log(f"read error {e!r}")
            time.sleep(0.2)
            continue
        if not data:
            continue
        buf += data
        # Commands are terminated by CR and/or LF (AtCommander sends \r\n).
        parts = buf.replace(b"\r\n", b"\n").replace(b"\r", b"\n").split(b"\n")
        buf = parts.pop()
        for raw in parts:
            cmd = raw.decode("ascii", "replace").strip()
            if not cmd:
                continue
            out = run_at(cmd)
            if not out.endswith(b"\n"):
                out += b"\r\n"
            try:
                os.write(master, out)
            except OSError as e:
                log(f"write error {e!r}")


if __name__ == "__main__":
    main()
