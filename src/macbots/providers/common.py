from __future__ import annotations

import asyncio
import os
from pathlib import Path

from ..settings import Settings


async def run_command(
    argv: list[str],
    *,
    cwd: str | Path | None = None,
    env: dict[str, str] | None = None,
    timeout: float | None = None,
) -> tuple[int, str, str]:
    proc = await asyncio.create_subprocess_exec(
        *argv,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=str(cwd) if cwd else None,
        env=env,
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return 124, "", "timeout"
    return (
        proc.returncode if proc.returncode is not None else 0,
        stdout.decode("utf-8", errors="replace"),
        stderr.decode("utf-8", errors="replace"),
    )


def first_line(text: str) -> str:
    for line in text.splitlines():
        line = line.strip()
        if line:
            return line
    return ""


def docker_env(settings: Settings) -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    if settings.paths.shared_dir is not None:
        env["HOST_SHARED_DIR"] = str(settings.resolve(settings.paths.shared_dir))
    if settings.ros is not None:
        env["ROS_DOMAIN_ID"] = settings.ros.domain_id
    return env


async def compose_exec(settings: Settings, script: str, timeout: float = 8.0) -> tuple[int, str, str]:
    if settings.docker is None:
        return 1, "", "docker settings are not configured"
    return await run_command(
        ["docker", "compose", "exec", "-T", settings.docker.service, "bash", "-lc", script],
        cwd=settings.paths.project_root,
        env=docker_env(settings),
        timeout=timeout,
    )
