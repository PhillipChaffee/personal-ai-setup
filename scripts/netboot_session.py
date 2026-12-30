"""Run a saved local Terraform apply through one synchronous Desktop handoff."""
from __future__ import annotations

from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager, suppress
import fcntl
import json
import os
from pathlib import Path
import select
import signal
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import threading
from typing import Any

_ADDRESSES = {"hcloud_firewall.brain", "hcloud_server.brain", "hcloud_ssh_key.brain"}
_CREATE_TIMEOUT = 600
_SETUP_TIMEOUT = 10800
_MAX_OUTPUT = 16 * 1024 * 1024
_COMPLETE = Callable[[dict[str, int], Callable[[], None]], None]
_EVENTS = Callable[[bytes, int | None], None]


class NotStarted(RuntimeError):
    """No Terraform process was launched. Status can safely reconcile an empty project."""


class _Expired(BaseException):
    """Interrupt the whole phase even when an individual operation retries errors."""


def _check(ok: bool) -> None:
    if not ok:
        raise RuntimeError("Could not verify the live Terraform apply. Inspect status before retrying.")


@contextmanager
def _timeout(seconds: float) -> Iterator[None]:
    def expired(_signum: int, _frame: object) -> None:
        raise _Expired

    previous = signal.signal(signal.SIGALRM, expired)
    try:
        signal.setitimer(signal.ITIMER_REAL, seconds)
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def _unique(fields: list[tuple[str, Any]]) -> dict[str, Any]:
    data = dict(fields)
    _check(len(fields) == len(data))
    return data


def _request(stream: socket.socket, pid: int, run_id: str) -> dict[str, int]:
    if sys.platform == "darwin":
        peer = stream.getsockopt(0, 2)  # SOL_LOCAL, LOCAL_PEERPID
    else:
        peer, _, _ = struct.unpack("iii", stream.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    _check(os.getpgid(peer) == pid)
    stream.settimeout(10)
    with stream.makefile("rb", buffering=0) as reader:
        line = reader.readline(512)
    _check(line.endswith(b"\n"))
    data = json.loads(line, object_pairs_hook=_unique)
    ids = data["ids"]
    _check(data == {"run_id": run_id, "ids": ids} and isinstance(ids, dict) and ids.keys() == _ADDRESSES)
    _check(all(type(i) is int and i > 0 for i in ids.values()))
    return dict(ids)


def _writer(fd: int) -> int:
    # F_GETLK identifies the process holding the conflicting whole-file lock.
    if sys.platform == "darwin":
        layout, query = "qqihh", (0, 0, 0, fcntl.F_RDLCK, os.SEEK_SET)
    else:
        layout, query = "hhqqi4x", (fcntl.F_RDLCK, os.SEEK_SET, 0, 0, 0)
    result = struct.unpack(layout, fcntl.fcntl(fd, fcntl.F_GETLK, struct.pack(layout, *query)))
    if sys.platform == "darwin":
        start, length, owner, kind, _ = result
    else:
        kind, _, start, length, owner = result
    _check(kind == fcntl.F_WRLCK and start == length == 0)
    return int(owner)


def _state(path: Path, pid: int) -> tuple[int, int, int, bytes]:
    _check(path.resolve() == path)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as state:
        fd = state.fileno()
        info = os.fstat(fd)
        _check(stat.S_ISREG(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o600
               and info.st_uid == os.getuid() and info.st_nlink == 1 and _writer(fd) == pid)
        raw = state.read(2_000_000)
        _check(0 < len(raw) < 2_000_000 and os.path.samestat(path.lstat(), info) and _writer(fd) == pid)
        return info.st_dev, info.st_ino, info.st_ctime_ns, raw


def _verify_resources(resources: list[dict[str, Any]], ids: dict[str, int]) -> None:
    remaining = dict(ids)
    for resource in resources:
        _check("module" not in resource and resource["mode"] == "managed"
               and resource["provider"] == 'provider["registry.terraform.io/hetznercloud/hcloud"]')
        expected = remaining.pop(resource["type"] + "." + resource["name"])
        instance, = resource["instances"]
        _check(not {"index_key", "deposed", "status"}.intersection(instance)
               and str(instance["attributes"]["id"]) == str(expected))
    _check(not remaining)


def _capture(fd: int, output: bytearray, started: threading.Event, stop: threading.Event) -> None:
    cursor = 0
    while not stop.is_set():
        if not select.select([fd], [], [], 0.1)[0]:
            continue
        chunk = os.read(fd, 65536)
        if not chunk:
            return
        output.extend(chunk)
        _check(len(output) <= _MAX_OUTPUT)
        while (end := output.find(b"\n", cursor)) >= 0:
            event = json.loads(output[cursor:end], object_pairs_hook=_unique)
            cursor = end + 1
            if event["type"] == "provision_start":
                hook = event["hook"]
                _check(not started.is_set() and hook["resource"]["addr"] == "terraform_data.desktop[0]"
                       and hook["provisioner"] == "local-exec")
                started.set()


def _stop(process: subprocess.Popen[bytes]) -> None:
    # Let a disconnected provisioner fail normally so Terraform can persist state.
    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        with suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGTERM)
        with suppress(subprocess.TimeoutExpired):
            process.wait(timeout=2)
    with suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)
    process.wait(timeout=2)


@contextmanager
def _client(server: socket.socket, process: subprocess.Popen[bytes],
            output: bytearray) -> Iterator[tuple[socket.socket, Future[None]]]:
    started, stop = threading.Event(), threading.Event()
    reader = None
    with ThreadPoolExecutor(1) as pool:
        try:
            assert process.stdout is not None
            reader = pool.submit(_capture, process.stdout.fileno(), output, started, stop)
            with _timeout(_CREATE_TIMEOUT):
                while not (started.wait(0.1) and select.select([server], [], [], 0.1)[0]):
                    _check(process.poll() is None and not reader.done())
                stream, _ = server.accept()
            with stream:
                server.close()
                yield stream, reader
            _check(process.wait(timeout=20) == 0)
            reader.result(timeout=2)
        except BaseException:
            server.close()
            _stop(process)
            if reader is not None:
                reader.result(timeout=2)
            raise
        finally:
            stop.set()


def apply(command: list[str], env: dict[str, str], run: Path, run_id: str,
          on_events: _EVENTS, complete: _COMPLETE) -> None:
    """Keep the native writer locked until the caller verifies the live Desktop."""
    output = bytearray()
    state = run / "terraform/terraform.tfstate"
    process = None
    try:
        if threading.current_thread() is not threading.main_thread() or signal.getitimer(signal.ITIMER_REAL)[0]:
            raise NotStarted
        root = "/private/tmp" if sys.platform == "darwin" else "/tmp"
        with tempfile.TemporaryDirectory(dir=root) as directory, socket.socket(socket.AF_UNIX) as server:
            address = directory + "/session"
            server.bind(address)
            server.listen(1)
            with subprocess.Popen(
                command, env={**env, "BRAIN_SESSION": address}, cwd=run, start_new_session=True,
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                umask=0o077,
            ) as process, _client(server, process, output) as (stream, reader):
                with _timeout(10):
                    ids = _request(stream, process.pid, run_id)
                pinned = _state(state, process.pid)
                raw = json.loads(pinned[-1], object_pairs_hook=_unique)
                _check(raw["version"] == 4 and raw["terraform_version"] == "1.16.2")
                _verify_resources(raw["resources"], ids)

                def guard() -> None:
                    _check(process.poll() is None and not reader.done()
                           and not select.select([stream], [], [], 0)[0]
                           and _state(state, process.pid) == pinned)

                with _timeout(_SETUP_TIMEOUT):
                    guard()
                    on_events(bytes(output), None)
                    guard()
                    complete(ids, guard)
                    guard()
                    stream.sendall(b"OK\n")
    except (_Expired, OSError, TypeError, ValueError, KeyError, subprocess.TimeoutExpired):
        if process is None:
            raise NotStarted from None
        raise RuntimeError("Could not verify the live Terraform handoff. Check status before retrying.") from None
    finally:
        on_events(bytes(output), process.returncode if process else None)
