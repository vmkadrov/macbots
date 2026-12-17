from __future__ import annotations

from ..models import CheckResult, Status
from ..settings import ComponentConfig, Settings
from .common import compose_exec, docker_env, first_line, run_command


async def check_docker_desktop(settings: Settings, key: str, component: ComponentConfig) -> CheckResult:
    env = docker_env(settings)
    code, out, err = await run_command(
        ["docker", "version", "--format", "{{.Server.Version}}"],
        env=env,
        timeout=4.0,
    )
    if code == 0:
        return CheckResult(key, key, Status.OK, f"daemon {out.strip()}")
    hint = component.install.text if component.install else ""
    return CheckResult(key, key, Status.FAIL, first_line(err or out), hint)


async def check_docker_container(settings: Settings, key: str, component: ComponentConfig) -> CheckResult:
    if settings.docker is None:
        return CheckResult(key, key, Status.FAIL, "docker settings are not configured")
    container = str(component.get("container", settings.docker.container))
    code, out, err = await run_command(
        ["docker", "inspect", "-f", "{{.State.Running}}", container],
        env=docker_env(settings),
        timeout=4.0,
    )
    if code == 0:
        running = out.strip().lower() == "true"
        return CheckResult(
            key,
            key,
            Status.RUNNING if running else Status.STOPPED,
            f"{container}: {'running' if running else 'stopped'}",
        )
    text = first_line(err or out)
    if "No such object" in text or "no such" in text.lower():
        return CheckResult(key, key, Status.STOPPED, "контейнер не создан")
    return CheckResult(key, key, Status.FAIL, text)


async def check_docker_process(settings: Settings, key: str, component: ComponentConfig) -> CheckResult:
    pattern = str(component.get("pattern", ""))
    if not pattern:
        return CheckResult(key, key, Status.FAIL, "pattern is not configured")
    code, out, _ = await compose_exec(settings, f"pgrep -af {pattern}", timeout=5.0)
    if code == 0 and out.strip():
        return CheckResult(key, key, Status.RUNNING, f"{pattern} в контейнере")
    return CheckResult(key, key, Status.STOPPED, f"{pattern} не запущен")


async def check_docker_image(settings: Settings, key: str, component: ComponentConfig) -> CheckResult:
    image = str(component.get("image", settings.docker.image if settings.docker else ""))
    if not image:
        return CheckResult(key, key, Status.FAIL, "image is not configured")
    code, out, err = await run_command(
        ["docker", "image", "inspect", image],
        env=docker_env(settings),
        timeout=4.0,
    )
    if code == 0:
        return CheckResult(key, key, Status.OK, image)
    hint = component.install.text if component.install else ""
    return CheckResult(key, key, Status.FAIL, f"образ {image} не найден", hint)
