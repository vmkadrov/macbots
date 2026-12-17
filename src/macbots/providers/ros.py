from __future__ import annotations

from ..models import CheckResult, Status
from ..settings import ComponentConfig, Settings
from .common import compose_exec, first_line


def _source_lines(settings: Settings) -> list[str]:
    if settings.ros is None:
        return []
    lines = [f"source {settings.ros.setup_container}"]
    if settings.ros.workspace_setup_container:
        lines.append(f"source {settings.ros.workspace_setup_container}")
    return lines


async def check_ros_env(settings: Settings, key: str, component: ComponentConfig) -> CheckResult:
    if settings.ros is None:
        return CheckResult(key, key, Status.FAIL, "ros settings are not configured")
    packages = [str(item) for item in component.get("packages", [])]
    versions = component.get("versions", {}) or {}
    commands = _source_lines(settings) + [
        "echo ROS_DISTRO=$ROS_DISTRO",
    ]
    for package in packages:
        commands.append(f"ros2 pkg prefix {package} >/dev/null || echo MISSING_PKG:{package}")
    for package in versions:
        commands.append(f"dpkg-query -W {package}")
    code, out, err = await compose_exec(settings, " && ".join(commands), timeout=8.0)
    if code != 0:
        detail = first_line(err or out)
        return CheckResult(key, key, Status.STOPPED, f"ROS недоступен: {detail}")
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    distro = next((line.split("=", 1)[1] for line in lines if line.startswith("ROS_DISTRO=")), "")
    missing = [line.split(":", 1)[1] for line in lines if line.startswith("MISSING_PKG:")]
    version_lines = [line for line in lines if line.startswith("ros-jazzy-")]
    bad_versions: list[str] = []
    for package, expected in versions.items():
        line = next((item for item in version_lines if item.startswith(package + "\t") or item.startswith(package + " ")), "")
        actual = line.split()[-1] if line else ""
        if expected and not actual.startswith(str(expected)):
            bad_versions.append(f"{package}: {actual or '?'} != {expected}")
    if distro == settings.ros.distro and not missing and not bad_versions:
        detail = f"{distro}"
        if version_lines:
            detail += "; " + "; ".join(version_lines)
        return CheckResult(key, key, Status.OK, detail)
    problems = []
    if distro != settings.ros.distro:
        problems.append(f"ROS_DISTRO={distro or '?'} != {settings.ros.distro}")
    if missing:
        problems.append("нет пакетов: " + ", ".join(missing))
    problems.extend(bad_versions)
    return CheckResult(key, key, Status.WARN, "; ".join(problems))


async def check_ros_topics(settings: Settings, key: str, component: ComponentConfig) -> CheckResult:
    topics_required = [str(item) for item in component.get("topics", [])]
    commands = _source_lines(settings) + ["timeout 5s ros2 topic list"]
    code, out, err = await compose_exec(settings, " && ".join(commands), timeout=8.0)
    topics = {line.strip() for line in out.splitlines() if line.strip().startswith("/")}
    missing = [topic for topic in topics_required if topic not in topics]
    if not missing and topics:
        return CheckResult(key, key, Status.RUNNING, " ".join(topics_required))
    if topics:
        return CheckResult(key, key, Status.WARN, "нет: " + ", ".join(missing))
    detail = first_line(err or out)
    return CheckResult(key, key, Status.STOPPED, detail or "базовых топиков нет")


async def check_ros_action(settings: Settings, key: str, component: ComponentConfig) -> CheckResult:
    action = str(component.get("action", ""))
    commands = _source_lines(settings) + ["timeout 5s ros2 action list"]
    code, out, _ = await compose_exec(settings, " && ".join(commands), timeout=8.0)
    if code == 0 and action and action in out:
        return CheckResult(key, key, Status.RUNNING, action)
    return CheckResult(key, key, Status.STOPPED, f"{action or 'action'} не найден")


async def check_path_exists(settings: Settings, key: str, component: ComponentConfig) -> CheckResult:
    path = settings.resolve(component.get("path"))
    if path is None:
        return CheckResult(key, key, Status.FAIL, "path is not configured")
    if path.exists():
        return CheckResult(key, key, Status.OK, str(path))
    return CheckResult(key, key, Status.WARN, f"не найден {path}")
