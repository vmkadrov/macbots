from __future__ import annotations

import asyncio

from ..models import CheckResult, Status
from ..providers import docker, host_process, macos_app, ollama, port, ros
from ..settings import ComponentConfig, Settings

async def check_docker_exec(settings: Settings, key: str, component: ComponentConfig) -> CheckResult:
    health = component.get("health") or {}
    health_type = health.get("type")
    checker = CHECKERS.get(health_type)
    if checker is None:
        return CheckResult(key, key, Status.UNKNOWN, "health is not configured")
    values = {k: v for k, v in health.items() if k != "type"}
    synthetic = ComponentConfig(type=str(health_type), **values)
    return await checker(settings, key, synthetic)


CHECKERS = {
    "macos_app": macos_app.check_macos_app,
    "port": port.check_port,
    "host_process": host_process.check_host_process,
    "docker_desktop": docker.check_docker_desktop,
    "docker_container": docker.check_docker_container,
    "docker_process": docker.check_docker_process,
    "process": docker.check_docker_process,
    "docker_image": docker.check_docker_image,
    "ros_env": ros.check_ros_env,
    "ros_topics": ros.check_ros_topics,
    "ros_action": ros.check_ros_action,
    "path_exists": ros.check_path_exists,
    "ollama": ollama.check_ollama,
    "docker_exec": check_docker_exec,
}


async def check_component(settings: Settings, key: str, component: ComponentConfig) -> CheckResult:
    checker = CHECKERS.get(component.type)
    if checker is None:
        return CheckResult(key, key, Status.FAIL, f"неизвестный тип компонента: {component.type}")
    try:
        result = await asyncio.wait_for(checker(settings, key, component), timeout=10.0)
    except Exception as exc:
        result = CheckResult(key, key, Status.FAIL, f"{type(exc).__name__}: {exc}")
    if component.install and not result.install_hint:
        hints = []
        if component.install.text:
            hints.append(component.install.text)
        if component.install.url:
            hints.append(component.install.url)
        if component.install.commands:
            hints.extend(component.install.commands)
        result.install_hint = " | ".join(hints)
    return result


async def check_all(settings: Settings) -> list[CheckResult]:
    items = [
        (key, component)
        for key, component in settings.components.items()
        if component.get("enabled", True)
    ]
    results: list[CheckResult] = []
    for key, component in items:
        results.append(await check_component(settings, key, component))
    return results
