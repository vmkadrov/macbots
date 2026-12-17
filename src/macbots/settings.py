from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field


class InstallHint(BaseModel):
    text: str = ""
    url: str | None = None
    commands: list[str] = Field(default_factory=list)


class PathSettings(BaseModel):
    project_root: Path
    docker_compose: Path | None = None
    local_server_script: Path | None = None
    shared_dir: Path | None = None
    logs_dir: Path = Path(".macbots/logs")
    profiles_dir: Path | None = None
    webots_pid_file: Path | None = None


class RosSettings(BaseModel):
    distro: str
    setup_container: str
    workspace_container: str
    workspace_setup_container: str
    domain_id: str = "30"


class DockerSettings(BaseModel):
    service: str = "ros"
    container: str
    image: str | None = None


class ComponentConfig(BaseModel):
    model_config = ConfigDict(extra="allow")

    type: str
    enabled: bool = True
    required: bool = True
    auto_start: bool = False
    stop_with_profile: bool = False
    start_timeout: float = 60.0
    install: InstallHint | None = None

    def get(self, key: str, default: Any = None) -> Any:
        if key in type(self).model_fields:
            return getattr(self, key)
        return (self.model_extra or {}).get(key, default)


class ProfileConfig(BaseModel):
    title: str = ""
    description: str = ""
    start: list[str] = Field(default_factory=list)
    tests: list[str] = Field(default_factory=list)
    planned: bool = False


class BuildTargetConfig(BaseModel):
    model_config = ConfigDict(extra="allow")

    title: str = ""
    description: str = ""
    type: str = "docker_exec"
    script: str | None = None
    command: list[str] = Field(default_factory=list)
    service: str | None = None
    cwd: Path | None = None
    env: dict[str, str] = Field(default_factory=dict)
    timeout: float = 600.0


class Settings(BaseModel):
    model_config = ConfigDict(extra="allow")

    version: int = 1
    paths: PathSettings
    ros: RosSettings | None = None
    docker: DockerSettings | None = None
    components: dict[str, ComponentConfig] = Field(default_factory=dict)
    profiles: dict[str, ProfileConfig] = Field(default_factory=dict)
    build: dict[str, BuildTargetConfig] = Field(default_factory=dict)
    tests: dict[str, Any] = Field(default_factory=dict)

    def resolve(self, value: str | Path | None) -> Path | None:
        if value is None:
            return None
        path = Path(os.path.expandvars(str(value))).expanduser()
        if not path.is_absolute():
            path = self.paths.project_root / path
        return path

    def component(self, key: str) -> ComponentConfig:
        return self.components[key]

    def teleop_port(self) -> int:
        teleop = self.components.get("teleop")
        if teleop is not None and teleop.get("udp_port") is not None:
            return int(teleop.get("udp_port"))
        return 8767

    @classmethod
    def load(cls, config_path: str | Path | None = None) -> "Settings":
        path = _find_config(config_path)
        data: dict[str, Any] = {}
        user_path = Path(
            os.environ.get("MACBOTS_USER_CONFIG")
            or Path.home() / ".config" / "macbots" / "settings.yaml"
        ).expanduser()
        if user_path.is_file() and user_path.resolve() != path.resolve():
            data = _merge(data, _read_yaml(user_path))
        project_data = _read_yaml(path)
        data = _merge(data, project_data)

        paths = data.setdefault("paths", {})
        root_raw = paths.get("project_root")
        if root_raw is None:
            root = path.parent
        else:
            root = Path(os.path.expandvars(str(root_raw))).expanduser()
            if not root.is_absolute():
                root = path.parent / root
        paths["project_root"] = str(root.resolve())

        return cls.model_validate(data)


def _find_config(config_path: str | Path | None) -> Path:
    if config_path is not None:
        path = Path(config_path).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"macbots config not found: {path}")
        return path

    env_path = os.environ.get("MACBOTS_CONFIG")
    if env_path:
        path = Path(env_path).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"macbots config not found: {path}")
        return path

    cwd = Path.cwd()
    for directory in [cwd, *cwd.parents]:
        for name in ("macbots.yaml", ".macbots.yaml"):
            candidate = directory / name
            if candidate.is_file():
                return candidate

    user_default = Path.home() / ".config" / "macbots" / "settings.yaml"
    if user_default.is_file():
        return user_default

    raise FileNotFoundError(
        "macbots config not found. Create macbots.yaml or set MACBOTS_CONFIG."
    )


def _read_yaml(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"macbots config must be a mapping: {path}")
    return data


def _merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge(result[key], value)
        else:
            result[key] = value
    return result
