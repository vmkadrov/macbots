from __future__ import annotations

from ..models import CheckResult, Status
from ..settings import ComponentConfig, Settings
from .common import run_command


async def check_macos_app(settings: Settings, key: str, component: ComponentConfig) -> CheckResult:
    raw_path = component.get("path")
    path = settings.resolve(raw_path)
    if path is None:
        return CheckResult(key, key, Status.FAIL, "path is not configured")

    if not path.exists():
        hint = component.install.text if component.install else ""
        return CheckResult(key, key, Status.FAIL, f"не найден {path}", hint)

    version_file = component.get("version_file")
    required = component.get("required_version")
    version = ""
    if version_file:
        file_path = path / str(version_file)
        if file_path.is_file():
            version = file_path.read_text(encoding="utf-8", errors="ignore").strip()
            if required and version != required:
                hint = component.install.text if component.install else ""
                return CheckResult(
                    key,
                    key,
                    Status.FAIL,
                    f"установлен {version or '?'}, нужен {required}",
                    hint,
                )

    code, out, _ = await run_command(["pgrep", "-f", str(path)], timeout=2.0)
    running = code == 0 and bool(out.strip())
    detail = f"{path}" + (f"; version={version}" if version else "")
    return CheckResult(key, key, Status.RUNNING if running else Status.STOPPED, detail)
