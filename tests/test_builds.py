from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from macbots.cli import main
from macbots.core.builds import run_build_target, run_builds
from macbots.settings import BuildTargetConfig, Settings


def make_settings(tmp_path: Path, targets: dict[str, BuildTargetConfig]) -> Settings:
    return Settings(paths={"project_root": str(tmp_path)}, build=targets)


def test_command_build_target_success(tmp_path: Path) -> None:
    settings = make_settings(
        tmp_path,
        {
            "demo": BuildTargetConfig(
                type="command",
                command=[
                    sys.executable,
                    "-c",
                    "import sys; print('built ' + sys.argv[1])",
                    "{project_root}",
                ],
            )
        },
    )
    logs: list[tuple[str, str]] = []
    ok = asyncio.run(
        run_build_target(settings, "demo", settings.build["demo"], lambda c, t: logs.append((c, t)))
    )
    assert ok
    assert any("built " + str(tmp_path) in text for _, text in logs)
    assert any("demo: OK" in text for _, text in logs)


def test_build_failure_returns_exit_code(tmp_path: Path) -> None:
    settings = make_settings(
        tmp_path,
        {
            "fail": BuildTargetConfig(
                type="command",
                command=[sys.executable, "-c", "raise SystemExit(3)"],
            )
        },
    )
    logs: list[tuple[str, str]] = []
    code = asyncio.run(run_builds(settings, ["fail"], lambda c, t: logs.append((c, t))))
    assert code == 1
    assert any("fail: FAIL (exit 3)" in text for _, text in logs)


def test_all_build_targets_run_in_declaration_order(tmp_path: Path) -> None:
    settings = make_settings(
        tmp_path,
        {
            "first": BuildTargetConfig(
                type="command",
                command=[sys.executable, "-c", "print('step first')"],
            ),
            "second": BuildTargetConfig(
                type="command",
                command=[sys.executable, "-c", "print('step second')"],
            ),
        },
    )
    logs: list[tuple[str, str]] = []
    code = asyncio.run(run_builds(settings, [], lambda c, t: logs.append((c, t))))
    assert code == 0
    texts = [text for _, text in logs]
    assert texts.index("step first") < texts.index("step second")


def test_unknown_build_target_returns_config_error(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, {"demo": BuildTargetConfig(command=[sys.executable, "-c", "pass"])})
    logs: list[tuple[str, str]] = []
    code = asyncio.run(run_builds(settings, ["nope"], lambda c, t: logs.append((c, t))))
    assert code == 2
    assert any("неизвестная цель: nope" in text for _, text in logs)


def test_cli_build_command(tmp_path: Path, capsys) -> None:
    config = tmp_path / "macbots.yaml"
    config.write_text(
        f"""
version: 1
paths:
  project_root: .
build:
  demo:
    type: command
    command: ["{sys.executable}", "-c", "print('cli build ok')"]
""".strip()
        + "\n",
        encoding="utf-8",
    )
    assert main(["--config", str(config), "build", "demo"]) == 0
    out = capsys.readouterr().out
    assert "[build:demo]" in out
    assert "cli build ok" in out
    assert "demo: OK" in out
