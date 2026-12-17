from __future__ import annotations

import sys
from pathlib import Path

from ..providers.common import docker_env
from ..settings import BuildTargetConfig, Settings
from ..shell import LogCallback, stream_command


def _render(settings: Settings, value: str) -> str:
    return (
        value.replace("{python}", sys.executable)
        .replace("{project_root}", str(settings.paths.project_root))
    )


def _compose_cwd(settings: Settings) -> Path:
    if settings.paths.docker_compose is not None:
        resolved = settings.resolve(settings.paths.docker_compose)
        if resolved is not None:
            return resolved.parent
    return settings.paths.project_root


def _build_env(settings: Settings, target: BuildTargetConfig) -> dict[str, str]:
    env = docker_env(settings)
    for key, value in target.env.items():
        env[_render(settings, str(key))] = _render(settings, str(value))
    return env


def _docker_exec_argv(settings: Settings, target: BuildTargetConfig) -> list[str] | None:
    if settings.docker is None:
        return None
    if not target.script:
        return None
    service = _render(settings, str(target.service or settings.docker.service))
    argv = ["docker", "compose", "exec", "-T"]
    for key, value in target.env.items():
        argv.extend(["-e", f"{_render(settings, str(key))}={_render(settings, str(value))}"])
    argv.extend([service, "bash", "-lc", _render(settings, target.script)])
    return argv


async def run_build_target(
    settings: Settings,
    name: str,
    target: BuildTargetConfig,
    log: LogCallback,
) -> bool:
    component = f"build:{name}"
    title = target.title or name
    log("build", f"{title} ({name})")
    if target.description:
        log("build", target.description)

    if target.type == "docker_exec":
        if settings.docker is None:
            log("build", f"{name}: docker settings не описаны")
            return False
        if not target.script:
            log("build", f"{name}: script не указан")
            return False
        argv = _docker_exec_argv(settings, target)
        assert argv is not None
        cwd = settings.resolve(target.cwd) if target.cwd is not None else _compose_cwd(settings)
    elif target.type in ("command", "host"):
        if not target.command:
            log("build", f"{name}: command не указан")
            return False
        argv = [_render(settings, str(item)) for item in target.command]
        cwd = settings.resolve(target.cwd) if target.cwd is not None else settings.paths.project_root
    else:
        log("build", f"{name}: неизвестный тип build-цели: {target.type}")
        return False

    if cwd is None:
        cwd = settings.paths.project_root
    log("build", f"cwd: {cwd}")
    code = await stream_command(
        argv,
        cwd=cwd,
        env=_build_env(settings, target),
        log=log,
        component=component,
        timeout=target.timeout,
    )
    if code != 0:
        log("build", f"{name}: FAIL (exit {code})")
        return False
    log("build", f"{name}: OK")
    return True


async def run_builds(
    settings: Settings,
    names: list[str] | None,
    log: LogCallback,
) -> int:
    if not settings.build:
        log("build", "build-цели не описаны в macbots.yaml")
        return 2
    selected = list(names) if names else list(settings.build)
    unknown = [name for name in selected if name not in settings.build]
    if unknown:
        log(
            "build",
            "неизвестная цель: "
            + ", ".join(unknown)
            + "; доступны: "
            + ", ".join(settings.build),
        )
        return 2
    for name in selected:
        if not await run_build_target(settings, name, settings.build[name], log):
            return 1
    return 0
