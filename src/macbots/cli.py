from __future__ import annotations

import argparse
import asyncio
import sys

from . import __version__
from .core.checks import check_all
from .models import Status
from .settings import Settings


def _print_build_log(component: str, text: str) -> None:
    print(f"[{component}] {text}")


def _print_checks(settings: Settings) -> int:
    results = asyncio.run(check_all(settings))
    width_name = max((len(key) for key in settings.components), default=10)
    failed_required = False
    for result in results:
        component = settings.components.get(result.key)
        required = bool(component.required) if component else True
        print(f"{result.key:<{width_name}}  {result.status.value.upper():<8}  {result.detail}")
        if result.install_hint and result.status in (Status.FAIL, Status.WARN):
            print(f"{'':<{width_name}}  → {result.install_hint}")
        if result.status == Status.FAIL and required:
            failed_required = True
    return 1 if failed_required else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="macbots")
    parser.add_argument("--version", action="store_true", help="Показать версию")
    parser.add_argument("--check", action="store_true", help="Проверить компоненты и выйти")
    parser.add_argument("--config", default=None, help="Путь к macbots.yaml")
    parser.add_argument(
        "command",
        nargs="?",
        choices=["build"],
        help="Явная команда: build — собрать цель (все цели, если TARGET не указан)",
    )
    parser.add_argument("targets", nargs="*", metavar="TARGET", help="Цели сборки для команды build")
    args = parser.parse_args(argv)

    if args.version:
        print(__version__)
        return 0

    try:
        settings = Settings.load(args.config)
    except Exception as exc:
        print(f"Ошибка загрузки настроек: {exc}", file=sys.stderr)
        return 2

    if args.command == "build":
        from .core.builds import run_builds

        return asyncio.run(run_builds(settings, args.targets, _print_build_log))

    if args.check:
        return _print_checks(settings)

    from .tui.app import main as tui_main

    tui_main(settings)
    return 0
