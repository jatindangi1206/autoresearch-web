"""Orchestrator: build → serve → measure → teardown.

Mirrors the one-command contract of autoresearch's `uv run train.py`:
the agent runs this, greps one scalar, decides keep/revert.

Sequence:
  1. Read harness.config.toml
  2. cd to site_path
  3. Run build_cmd (fail-fast -> status: build_fail)
  4. Start serve_cmd in background, wait for port
  5. Run measure.measure_site()
  6. Kill serve, clean up
"""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib  # type: ignore

HARNESS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS_DIR))
import measure  # noqa: E402


def _load_config() -> dict:
    with (HARNESS_DIR / "harness.config.toml").open("rb") as f:
        return tomllib.load(f)


def _port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        try:
            s.connect((host, port))
            return True
        except OSError:
            return False


def _kill_port(port: int) -> None:
    """Kill any process bound to `port`. Best-effort; swallows errors because
    the common case is no process bound, which should not fail the run."""
    try:
        out = subprocess.run(
            ["lsof", "-t", f"-i:{port}"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        pids = [int(p) for p in out.stdout.split() if p.strip().isdigit()]
        for pid in pids:
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        if pids:
            time.sleep(1.0)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass


def _wait_for_port(host: str, port: int, timeout: float) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if _port_open(host, port):
            return True
        time.sleep(0.5)
    return False


def _dist_is_stale(site_path: Path) -> bool:
    """Refuse to measure if build output is older than any src file.
    Catches the common failure mode where build_cmd silently no-op'd and
    we'd otherwise measure a stale dist/."""
    dist = site_path / "dist"
    if not dist.exists():
        return True
    dist_mtime = max(
        (p.stat().st_mtime for p in dist.rglob("*") if p.is_file()),
        default=0.0,
    )
    src_mtime = max(
        (p.stat().st_mtime for p in (site_path / "src").rglob("*") if p.is_file()),
        default=0.0,
    )
    return src_mtime > dist_mtime


def run_experiment() -> int:
    cfg = _load_config()
    site_path = (HARNESS_DIR.parent / cfg["site"]["site_path"]).resolve()
    build_cmd = cfg["site"]["build_cmd"]
    serve_cmd = cfg["site"]["serve_cmd"]
    serve_port = int(cfg["site"]["serve_port"])

    # 1. Pre-flight: clear the port if a prior preview died ungracefully.
    _kill_port(serve_port)

    # 2. Build.
    t_build = time.time()
    sys.stderr.write(f"[run] build: {build_cmd}\n")
    build = subprocess.run(build_cmd, shell=True, cwd=site_path)
    if build.returncode != 0:
        print("---")
        print("status:           build_fail")
        print(f"build_seconds:    {time.time() - t_build:.1f}")
        return 1

    if _dist_is_stale(site_path):
        print("---")
        print("status:           build_stale")
        print("note:             build_cmd ran but dist/ older than src/ — refusing to measure")
        return 1

    # 3. Start preview in background.
    sys.stderr.write(f"[run] serve: {serve_cmd}\n")
    serve = subprocess.Popen(
        serve_cmd,
        shell=True,
        cwd=site_path,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        preexec_fn=os.setsid,
    )
    try:
        if not _wait_for_port("127.0.0.1", serve_port, timeout=30.0):
            print("---")
            print("status:           serve_fail")
            print("note:             preview server did not open port in 30s")
            return 1

        # 4. Measure.
        rc = measure.measure_site()
        return rc
    finally:
        # 5. Teardown.
        try:
            os.killpg(os.getpgid(serve.pid), signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            serve.wait(timeout=5)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(serve.pid), signal.SIGKILL)
            except ProcessLookupError:
                pass
        _kill_port(serve_port)


if __name__ == "__main__":
    raise SystemExit(run_experiment())
