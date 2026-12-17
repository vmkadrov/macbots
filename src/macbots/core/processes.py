from __future__ import annotations

import asyncio
import os
import signal
import time
from dataclasses import dataclass
from pathlib import Path

from ..settings import Settings
from ..shell import LogCallback


@dataclass
class ManagedProcess:
    name: str
    proc: asyncio.subprocess.Process
    log_path: Path
    started_at: float
    reader_task: asyncio.Task | None = None


class ProcessManager:
    def __init__(self, settings: Settings, log_cb: LogCallback, logs_dir: Path) -> None:
        self.settings = settings
        self.log_cb = log_cb
        self.logs_dir = logs_dir
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self._procs: dict[str, ManagedProcess] = {}

    def is_running(self, name: str) -> bool:
        entry = self._procs.get(name)
        return bool(entry and entry.proc.returncode is None)

    def managed_names(self) -> list[str]:
        return [name for name, entry in self._procs.items() if entry.proc.returncode is None]

    def log_path(self, name: str) -> Path:
        return self.logs_dir / f"{name}.log"

    async def start(
        self,
        name: str,
        argv: list[str],
        *,
        cwd: str | Path | None = None,
        env: dict[str, str] | None = None,
    ) -> bool:
        existing = self._procs.get(name)
        if existing and existing.proc.returncode is None:
            self.log_cb("tui", f"{name} уже запущен (pid={existing.proc.pid})")
            return False

        path = self.log_path(name)
        path.write_text("", encoding="utf-8")
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            cwd=str(cwd) if cwd else None,
            env=env,
            start_new_session=True,
        )
        entry = ManagedProcess(
            name=name,
            proc=proc,
            log_path=path,
            started_at=time.monotonic(),
        )
        entry.reader_task = asyncio.create_task(self._pump(entry))
        self._procs[name] = entry
        self.log_cb("tui", f"Запущен {name} (pid={proc.pid})")
        return True

    async def _pump(self, entry: ManagedProcess) -> None:
        assert entry.proc.stdout is not None
        with entry.log_path.open("a", encoding="utf-8") as file:
            while True:
                raw = await entry.proc.stdout.readline()
                if not raw:
                    break
                line = raw.decode("utf-8", errors="replace").rstrip()
                file.write(line + "\n")
                file.flush()
                self.log_cb(entry.name, line)
        code = await entry.proc.wait()
        self.log_cb("tui", f"{entry.name} завершился с кодом {code}")

    async def stop(self, name: str, timeout: float = 10.0) -> bool:
        entry = self._procs.get(name)
        if entry is None:
            return False
        if entry.proc.returncode is not None:
            return False

        self.log_cb("tui", f"Останавливаю {name} (pid={entry.proc.pid})")
        first_signal = signal.SIGTERM if name in ("webots_server", "local_server") else signal.SIGINT
        try:
            os.killpg(entry.proc.pid, first_signal)
        except OSError:
            try:
                entry.proc.send_signal(first_signal)
            except ProcessLookupError:
                pass

        try:
            await asyncio.wait_for(entry.proc.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            try:
                os.killpg(entry.proc.pid, signal.SIGTERM)
            except OSError:
                entry.proc.terminate()
            try:
                await asyncio.wait_for(entry.proc.wait(), timeout=5.0)
            except asyncio.TimeoutError:
                try:
                    os.killpg(entry.proc.pid, signal.SIGKILL)
                except OSError:
                    entry.proc.kill()
                await entry.proc.wait()

        if entry.reader_task and not entry.reader_task.done():
            try:
                await asyncio.wait_for(entry.reader_task, timeout=2.0)
            except asyncio.TimeoutError:
                entry.reader_task.cancel()
        return True

    async def stop_all(self, *, include: list[str] | None = None) -> None:
        names = include if include is not None else list(self._procs.keys())
        for name in reversed(names):
            await self.stop(name)
