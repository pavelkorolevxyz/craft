"""Shared helpers for the Craft development commands."""

from __future__ import annotations

import atexit
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
MANIFEST = json.loads((ROOT / "scripts/craft.json").read_text(encoding="utf-8"))


def run(*args: str | Path, cwd: Path = ROOT, capture: bool = True) -> subprocess.CompletedProcess[str]:
    command = [str(arg) for arg in args]
    return subprocess.run(command, cwd=cwd, check=True, text=True, capture_output=capture)


BROWSER = MANIFEST["browser"]
VIEWPORTS: tuple[tuple[int, int], ...] = tuple((width, height) for width, height in BROWSER["viewports"])


def chromium() -> str:
    """CHROMIUM wins. Then the names in craft.json on PATH, then the macOS and Windows install paths.

    cdp.mjs walks the same list in the same order.
    """
    configured = os.environ.get("CHROMIUM")
    if configured:
        return configured
    for candidate in BROWSER["chromium"]:
        if "/" not in candidate:
            found = shutil.which(candidate)
        else:
            expanded = os.path.expanduser(os.path.expandvars(candidate))
            found = expanded if "$" not in expanded and os.path.isfile(expanded) else None
        if found:
            return found
    raise SystemExit("Chromium is required. If it is not on PATH, set CHROMIUM=/path/to/browser.")


def node() -> str:
    found = shutil.which("node")
    if not found:
        raise SystemExit("Node.js is required to check JavaScript syntax.")
    return found


class BrowserSession:
    """One Chromium for a test run instead of a cold start per page (browser_session.mjs).

    Requests may come from several threads at once; the session runs up to
    four of them in parallel. While it is open, CRAFT_CDP_ENDPOINT points
    child processes (page_check.mjs, deck_probe.mjs) at the same browser.
    """

    _shared: "BrowserSession | None" = None
    _shared_lock = threading.Lock()

    def __init__(self) -> None:
        # A session started inside another one (a test run under make, for
        # example) puts the outer endpoint back when it closes.
        self._previous = os.environ.get("CRAFT_CDP_ENDPOINT")
        self.endpoint: str | None = None
        self.process = subprocess.Popen(
            [node(), str(ROOT / "scripts/browser_session.mjs")],
            cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
        )
        self._lock = threading.Lock()
        self._pending: dict[int, list] = {}
        self._next = 0
        self._ended = False
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()
        atexit.register(self.close)
        try:
            self.endpoint = self.request(op="endpoint")["endpoint"]
        except BaseException:
            self.close()
            raise
        os.environ["CRAFT_CDP_ENDPOINT"] = self.endpoint

    @classmethod
    def shared(cls) -> "BrowserSession":
        with cls._shared_lock:
            if cls._shared is None or cls._shared.process.poll() is not None or cls._shared._ended:
                cls._shared = cls()
            return cls._shared

    def _release_endpoint(self) -> None:
        """Gives CRAFT_CDP_ENDPOINT back if it still points at this session."""
        if self.endpoint and os.environ.get("CRAFT_CDP_ENDPOINT") == self.endpoint:
            if self._previous is None:
                os.environ.pop("CRAFT_CDP_ENDPOINT", None)
            else:
                os.environ["CRAFT_CDP_ENDPOINT"] = self._previous

    def _read(self) -> None:
        assert self.process.stdout
        try:
            for line in self.process.stdout:
                try:
                    answer = json.loads(line)
                except ValueError:
                    continue
                with self._lock:
                    slot = self._pending.pop(answer.pop("id", None), None)
                if slot:
                    slot[1] = answer
                    slot[0].set()
        finally:
            # The session ended, maybe in a crash. Child processes must not
            # look for this browser any more, and every waiting request wakes.
            with self._lock:
                self._ended = True
                self._release_endpoint()
                for slot in self._pending.values():
                    slot[0].set()
                self._pending.clear()

    def request(self, **payload: object) -> dict:
        assert self.process.stdin
        slot: list = [threading.Event(), {}]
        with self._lock:
            if self._ended:
                raise AssertionError("browser session: the session has ended")
            self._next += 1
            ident = self._next
            self._pending[ident] = slot
            self.process.stdin.write(json.dumps({"id": ident, **payload}) + "\n")
            self.process.stdin.flush()
        slot[0].wait()
        answer = slot[1]
        if "error" in answer or not answer:
            raise AssertionError(f"browser session: {answer.get('error', 'no answer')}")
        return answer

    def dump(self, url: str, width: int, height: int, title: str = "") -> str:
        """The DOM once the page has set a new title, like chromium --dump-dom."""
        return self.request(op="dump", url=url, width=width, height=height, title=title)["html"]

    def pdf(self, url: str, target: Path, width: int, height: int) -> int:
        return self.request(op="pdf", url=url, width=width, height=height, path=str(target))["bytes"]

    def shot(self, url: str, target: Path, width: int, height: int) -> int:
        return self.request(op="shot", url=url, width=width, height=height, path=str(target))["bytes"]

    def close(self) -> None:
        with self._lock:
            self._release_endpoint()
        if self.process.poll() is None:
            assert self.process.stdin
            try:
                self.process.stdin.close()
            except OSError:
                pass
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self._reader.join(timeout=5)


def scaffold(target: Path, surface: str, template: str, title: str = "Craft check") -> None:
    args: list[str | Path] = [
        sys.executable,
        ROOT / "scripts/scaffold.py",
        target,
        "--surface",
        surface,
        "--template",
        template,
        "--title",
        title,
    ]
    run(*args)


def scaffold_matrix(root: Path) -> dict[str, Path]:
    outputs: dict[str, Path] = {}
    for surface, definition in MANIFEST["surfaces"].items():
        for template in definition["templates"]:
            key = f"{surface}-{template}"
            target = root / key
            scaffold(target, surface, template)
            outputs[key] = target
    return outputs


def chromium_env() -> dict[str, str]:
    """Environment for a direct Chromium launch.

    Chromium puts its singleton Unix socket under TMPDIR, and a socket path has a
    limit of about 104 bytes. With a long TMPDIR it aborts at start, so it gets /tmp.
    shortTempBase() in cdp.mjs makes the same choice.
    """
    env = os.environ.copy()
    base = tempfile.gettempdir()
    if os.name != "nt" and len(base) > 40 and Path("/tmp").is_dir():
        env["TMPDIR"] = "/tmp"
    return env


def chromium_args(width: int, height: int) -> list[str]:
    return [
        chromium(),
        "--headless",
        "--disable-gpu",
        "--no-sandbox",
        "--hide-scrollbars",
        "--run-all-compositor-stages-before-draw",
        "--virtual-time-budget=1200",
        f"--window-size={width},{height}",
    ]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
