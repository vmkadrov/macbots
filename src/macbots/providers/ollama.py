from __future__ import annotations

import asyncio
import json
import urllib.request

from ..models import CheckResult, Status
from ..settings import ComponentConfig, Settings


def _fetch_tags(url: str) -> list[str]:
    with urllib.request.urlopen(url.rstrip("/") + "/api/tags", timeout=2.0) as response:
        payload = json.loads(response.read().decode("utf-8"))
    return [item.get("name", "") for item in payload.get("models", [])]


async def check_ollama(settings: Settings, key: str, component: ComponentConfig) -> CheckResult:
    url = str(component.get("url", "http://localhost:11434"))
    model = str(component.get("model", ""))
    try:
        models = await asyncio.wait_for(asyncio.to_thread(_fetch_tags, url), timeout=3.0)
    except Exception:
        hint = component.install.text if component.install else ""
        return CheckResult(key, key, Status.WARN, "Ollama не отвечает", hint)
    if model and model in models:
        return CheckResult(key, key, Status.OK, f"{model} готова")
    hint = f"ollama pull {model}" if model else ""
    return CheckResult(key, key, Status.WARN, f"модель {model} не найдена", hint)
