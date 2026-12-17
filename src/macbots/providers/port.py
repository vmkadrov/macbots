from __future__ import annotations

from ..models import CheckResult, Status
from ..settings import ComponentConfig, Settings
from .common import run_command


async def check_port(settings: Settings, key: str, component: ComponentConfig) -> CheckResult:
    port = component.get("port")
    if port is None:
        return CheckResult(key, key, Status.FAIL, "port is not configured")

    code, out, _ = await run_command(
        ["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN"],
        timeout=2.0,
    )
    if code == 0 and out.strip():
        return CheckResult(key, key, Status.RUNNING, f"порт {port} слушает")
    return CheckResult(key, key, Status.STOPPED, f"порт {port} свободен")
