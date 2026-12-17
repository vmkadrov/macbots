from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Status(str, Enum):
    UNKNOWN = "unknown"
    CHECKING = "checking"
    OK = "ok"
    WARN = "warn"
    FAIL = "fail"
    STARTING = "starting"
    RUNNING = "running"
    STOPPED = "stopped"


@dataclass
class CheckResult:
    key: str
    name: str
    status: Status
    detail: str = ""
    install_hint: str = ""
