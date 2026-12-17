from __future__ import annotations

from ..models import CheckResult, Status
from ..settings import ComponentConfig, Settings
from .common import run_command
from .port import check_port


async def check_host_process(settings: Settings, key: str, component: ComponentConfig) -> CheckResult:
    health = component.get("health") or {}
    health_type = health.get("type")
    if health_type == "port":
        port_component = ComponentConfig(type="port", port=health.get("port"))
        result = await check_port(settings, key, port_component)
        return result
    if health_type == "process":
        pattern = str(health.get("pattern", ""))
        if not pattern:
            return CheckResult(key, key, Status.FAIL, "health.pattern is not configured")
        code, out, _ = await run_command(["pgrep", "-f", pattern], timeout=2.0)
        if code == 0 and out.strip():
            return CheckResult(key, key, Status.RUNNING, pattern)
        return CheckResult(key, key, Status.STOPPED, f"{pattern} не запущен")
    return CheckResult(key, key, Status.UNKNOWN, "health is not configured")
