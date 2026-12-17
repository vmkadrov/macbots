from __future__ import annotations

from pathlib import Path

import pytest

from macbots.models import Status
from macbots.settings import Settings


def write_config(tmp_path: Path, extra: str = "") -> Path:
    config = tmp_path / "macbots.yaml"
    config.write_text(
        """
version: 1
paths:
  project_root: .
  docker_compose: docker-compose.yml
  logs_dir: data/logs
ros:
  distro: jazzy
  setup_container: /opt/ros/jazzy/setup.bash
  workspace_container: /workspace/ros_ws
  workspace_setup_container: /workspace/ros_ws/install/setup.bash
docker:
  service: ros
  container: cognitive-ros
components:
  demo:
    type: port
    port: 1234
profiles:
  phase0:
    start: [demo]
""".strip()
        + "\n"
        + extra,
        encoding="utf-8",
    )
    return config


def test_settings_resolve_relative_paths(tmp_path: Path) -> None:
    config = write_config(tmp_path)
    settings = Settings.load(config)
    assert settings.paths.project_root == tmp_path
    assert settings.resolve("ros_ws/install") == tmp_path / "ros_ws" / "install"
    assert settings.component("demo").get("port") == 1234


def test_settings_load_with_explicit_root(tmp_path: Path) -> None:
    config = write_config(tmp_path)
    settings = Settings.load(config)
    assert settings.profiles["phase0"].start == ["demo"]
    assert settings.ros is not None
    assert settings.ros.distro == "jazzy"


def test_missing_config_raises() -> None:
    with pytest.raises(FileNotFoundError):
        Settings.load("/definitely/not/macbots.yaml")


def test_settings_load_build_targets(tmp_path: Path) -> None:
    config = write_config(
        tmp_path,
        extra="""
build:
  image:
    title: Docker image
    type: command
    command: ["docker", "compose", "build", "ros"]
    timeout: 1800
  workspace:
    type: docker_exec
    script: "colcon build --symlink-install"
""",
    )
    settings = Settings.load(config)
    assert set(settings.build) == {"image", "workspace"}
    assert settings.build["image"].command == ["docker", "compose", "build", "ros"]
    assert settings.build["workspace"].type == "docker_exec"
    assert settings.build["workspace"].timeout == 600.0
