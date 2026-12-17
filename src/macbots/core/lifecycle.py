from __future__ import annotations

import asyncio
import os
import shutil
import signal
import sys
import time
from pathlib import Path

from ..models import Status
from .processes import ProcessManager
from ..providers.common import compose_exec, docker_env, first_line, run_command
from ..settings import ComponentConfig, ProfileConfig, Settings
from ..shell import LogCallback
from .checks import check_all, check_component


class WorkflowError(RuntimeError):
    pass


class WorkflowController:
    def __init__(self, settings: Settings, pm: ProcessManager, log: LogCallback) -> None:
        self.settings = settings
        self.pm = pm
        self.log = log
        self._started: set[str] = set()
        self._status_cache: dict[str, Status] = {}

    def _component(self, key: str) -> ComponentConfig:
        if key not in self.settings.components:
            raise WorkflowError(f"компонент {key} не описан в настройках")
        return self.settings.components[key]

    def _render(self, value: str) -> str:
        return (
            value.replace("{python}", sys.executable)
            .replace("{project_root}", str(self.settings.paths.project_root))
        )

    def _render_command(self, argv: list[str]) -> list[str]:
        return [self._render(str(item)) for item in argv]

    def _compose_cwd(self) -> Path:
        path = self.settings.paths.docker_compose
        if path is None:
            return self.settings.paths.project_root
        resolved = self.settings.resolve(path)
        return resolved.parent if resolved else self.settings.paths.project_root

    async def _check(self, key: str) -> Status:
        result = await check_component(self.settings, key, self._component(key))
        return result.status

    async def _wait_healthy(self, key: str, timeout: float) -> tuple[bool, str]:
        deadline = time.monotonic() + timeout
        last = "нет данных"
        while time.monotonic() < deadline:
            result = await check_component(self.settings, key, self._component(key))
            last = result.detail
            if result.status in (Status.OK, Status.RUNNING):
                return True, last
            await asyncio.sleep(0.5)
        return False, last

    def _log_hint(self, key: str, detail: str) -> None:
        component = self._component(key)
        self.log("macbots", f"{key}: {detail}")
        if component.install:
            if component.install.text:
                self.log("macbots", f"{key}: {component.install.text}")
            if component.install.url:
                self.log("macbots", f"{key}: {component.install.url}")
            for command in component.install.commands:
                self.log("macbots", f"{key}: $ {command}")

    async def _docker_ready(self) -> bool:
        code, out, err = await run_command(
            ["docker", "version", "--format", "{{.Server.Version}}"],
            env=docker_env(self.settings),
            timeout=3.0,
        )
        return code == 0 and bool(out.strip())

    async def _start_docker_desktop(self, key: str, component: ComponentConfig) -> bool:
        if await self._docker_ready():
            self.log("macbots", "Docker daemon уже доступен")
            return True
        app_name = component.get("app_name")
        if not app_name:
            self._log_hint(key, "app_name не указан в настройках")
            return False
        self.log("docker", f"Запускаю {app_name}")
        await run_command(["open", "-a", str(app_name)], timeout=5.0)
        for attempt in range(1, 31):
            await asyncio.sleep(4)
            if await self._docker_ready():
                self.log("docker", "Docker daemon готов")
                self._started.add(key)
                return True
            if attempt % 5 == 0:
                self.log("docker", f"Жду Docker Desktop... ({attempt * 4}s)")
        self._log_hint(key, "Docker Desktop не запустился за 120 секунд")
        return False

    async def _image_exists(self, image: str | None) -> bool:
        if not image:
            return True
        code, _, _ = await run_command(
            ["docker", "image", "inspect", image],
            env=docker_env(self.settings),
            timeout=4.0,
        )
        return code == 0

    async def _start_docker_container(self, key: str, component: ComponentConfig) -> bool:
        if self._component_status(key) == Status.RUNNING:
            self.log("docker", "контейнер уже запущен")
            return True
        if self.settings.docker is None:
            self._log_hint(key, "docker settings не описаны")
            return False
        image = component.get("image", self.settings.docker.image)
        if not await self._image_exists(str(image) if image else None):
            self._log_hint(key, f"образ {image} не найден; сначала соберите его вручную")
            return False
        service = str(component.get("service", self.settings.docker.service))
        self.log("docker", f"docker compose up -d {service}")
        code = await self._stream(
            ["docker", "compose", "up", "-d", "--no-build", service],
            cwd=self._compose_cwd(),
            env=docker_env(self.settings),
            component="docker",
            timeout=120.0,
        )
        if code != 0:
            return False
        for _ in range(15):
            await asyncio.sleep(1)
            if await self._check(key) == Status.RUNNING:
                self._started.add(key)
                self.log("docker", "контейнер запущен")
                return True
        self._log_hint(key, "контейнер не перешёл в running")
        return False

    async def _stream(
        self,
        argv: list[str],
        *,
        cwd: Path | None = None,
        env: dict[str, str] | None = None,
        component: str = "tui",
        timeout: float | None = None,
    ) -> int:
        from ..shell import stream_command

        return await stream_command(
            argv,
            cwd=cwd,
            env=env,
            log=self.log,
            component=component,
            timeout=timeout,
        )

    def _component_status(self, key: str) -> Status:
        return self._status_cache.get(key, Status.UNKNOWN)

    async def _start_macos_app(self, key: str, component: ComponentConfig) -> bool:
        if await self._check(key) == Status.RUNNING:
            self.log(key, "уже запущен")
            return True
        raw_path = component.get("path")
        if raw_path is None:
            self._log_hint(key, "path не указан")
            return False
        path = self.settings.resolve(raw_path)
        if path is None or not path.exists():
            self._log_hint(key, f"не найден {path}")
            return False
        code, out, err = await run_command(["open", "-a", str(path)], timeout=10.0)
        if code != 0:
            self._log_hint(key, f"не удалось запустить: {first_line(out or err)}")
            return False
        for _ in range(20):
            await asyncio.sleep(0.5)
            if await self._check(key) == Status.RUNNING:
                self._started.add(key)
                self.log(key, "запущен")
                return True
        self._log_hint(key, "не появился в процессах")
        return False

    async def _start_host_process(self, key: str, component: ComponentConfig) -> bool:
        if await self._check(key) == Status.RUNNING:
            self.log(key, "уже запущен")
            return True
        raw = component.get("command")
        if not raw:
            self._log_hint(key, "command не указан")
            return False
        argv = self._render_command(list(raw))
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        raw_env = component.get("env") or {}
        for env_key, env_value in raw_env.items():
            env[str(env_key)] = self._render(str(env_value))
        await self.pm.start(
            key,
            argv,
            cwd=self.settings.paths.project_root,
            env=env,
        )
        self._started.add(key)
        health = component.get("health") or {}
        if health:
            ok, detail = await self._wait_healthy(key, float(component.start_timeout))
            if not ok:
                self._log_hint(key, f"не поднялся: {detail}")
                return False
        return True

    async def _start_docker_exec(self, key: str, component: ComponentConfig) -> bool:
        if self.pm.is_running(key) or await self._check(key) == Status.RUNNING:
            self.log(key, "уже запущен")
            return True
        if self.settings.docker is None:
            self._log_hint(key, "docker settings не описаны")
            return False
        script = component.get("script")
        if not script:
            self._log_hint(key, "script не указан")
            return False
        await self.pm.start(
            key,
            [
                "docker",
                "compose",
                "exec",
                "-T",
                self.settings.docker.service,
                "bash",
                "-lc",
                str(script),
            ],
            cwd=self._compose_cwd(),
            env=docker_env(self.settings),
        )
        self._started.add(key)
        health = component.get("health") or {}
        if health:
            ok, detail = await self._wait_healthy(key, float(component.start_timeout))
            if not ok:
                self._log_hint(key, f"не поднялся: {detail}")
                return False
        return True

    def _ollama_model_on_disk(self, component: ComponentConfig) -> bool:
        model = str(component.get("model", ""))
        if not model:
            return False
        models_dir_raw = component.get("models_dir") or "~/.ollama/models"
        models_dir = Path(os.path.expandvars(str(models_dir_raw))).expanduser()
        if not models_dir.is_absolute():
            models_dir = self.settings.paths.project_root / models_dir
        manifest = component.get("model_manifest")
        if manifest:
            return (models_dir / str(manifest)).is_file()
        name, _, tag = model.partition(":")
        tag = tag or "latest"
        candidates = [
            models_dir / "manifests" / "registry.ollama.ai" / "library" / name / tag,
            models_dir / "manifests" / "registry.ollama.ai" / name / tag,
        ]
        return any(path.is_file() for path in candidates)

    async def _start_ollama(self, key: str, component: ComponentConfig) -> bool:
        if await self._check(key) == Status.RUNNING or await self._check(key) == Status.OK:
            self.log(key, "Ollama уже готов")
            return True
        binary = str(component.get("binary", "ollama"))
        if shutil.which(binary) is None and not Path(binary).exists():
            self._log_hint(key, "команда ollama не найдена; установите Ollama")
            return False
        if not self._ollama_model_on_disk(component):
            self._log_hint(key, f"модель {component.get('model')} не найдена; установите её вручную")
            return False
        command = component.get("command") or [binary, "serve"]
        argv = self._render_command(list(command))
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        raw_env = component.get("env") or {}
        for env_key, env_value in raw_env.items():
            env[str(env_key)] = self._render(str(env_value))
        await self.pm.start(key, argv, cwd=self.settings.paths.project_root, env=env)
        self._started.add(key)
        ok, detail = await self._wait_healthy(key, float(component.start_timeout))
        if not ok:
            self._log_hint(key, f"Ollama не поднялся: {detail}")
            return False
        return True

    async def start_component(self, key: str) -> bool:
        component = self._component(key)
        if not component.enabled:
            self.log("macbots", f"{key}: отключён в настройках")
            return True
        self._status_cache[key] = await self._check(key)
        health = component.get("health") or {}
        current = self._status_cache[key]
        if current in (Status.OK, Status.RUNNING):
            self.log("macbots", f"{key}: уже готов")
            return True

        component_type = component.type
        if component_type == "macos_app":
            return await self._start_macos_app(key, component)
        if component_type == "docker_desktop":
            return await self._start_docker_desktop(key, component)
        if component_type == "docker_container":
            return await self._start_docker_container(key, component)
        if component_type == "host_process":
            return await self._start_host_process(key, component)
        if component_type == "docker_exec":
            return await self._start_docker_exec(key, component)
        if component_type == "ollama":
            return await self._start_ollama(key, component)

        result = await check_component(self.settings, key, component)
        if result.status in (Status.OK, Status.RUNNING):
            return True
        self._log_hint(key, result.detail or "компонент недоступен")
        return False

    async def _kill_pid_file(self, component: ComponentConfig) -> None:
        raw = component.get("pid_file")
        if raw is None:
            return
        path = self.settings.resolve(raw)
        if path is None or not path.is_file():
            return
        try:
            pid = int(path.read_text(encoding="utf-8").strip())
        except Exception:
            pid = None
        if pid:
            self.log("macbots", f"Останавливаю процесс из {path} (pid={pid})")
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pid = None
            if pid:
                for _ in range(20):
                    await asyncio.sleep(0.25)
                    try:
                        os.kill(pid, 0)
                    except OSError:
                        pid = None
                        break
                if pid:
                    try:
                        os.kill(pid, signal.SIGKILL)
                    except OSError:
                        pass
        try:
            path.unlink()
        except OSError:
            pass

    async def stop_component(self, key: str) -> None:
        component = self._component(key)
        if component.type == "macos_app":
            if key not in self._started:
                return
            app_name = component.get("app_name")
            if not app_name:
                raw_path = component.get("path")
                app_name = Path(str(raw_path)).stem if raw_path else None
            if app_name:
                await run_command(
                    ["osascript", "-e", f'tell application "{app_name}" to quit'],
                    timeout=5.0,
                )
            path = self.settings.resolve(component.get("path"))
            if path is not None:
                code, out, _ = await run_command(["pgrep", "-f", str(path)], timeout=2.0)
                if code == 0 and out.strip():
                    await run_command(["pkill", "-f", str(path)], timeout=5.0)
            self._started.discard(key)
            return
        if component.type == "docker_container":
            if key not in self._started or self.settings.docker is None:
                return
            stop_mode = str(component.get("stop_mode", "down"))
            command = ["docker", "compose", "down"] if stop_mode == "down" else ["docker", "compose", "stop", self.settings.docker.service]
            await self._stream(command, cwd=self._compose_cwd(), env=docker_env(self.settings), component="docker", timeout=60.0)
            self._started.discard(key)
            return
        if component.type in ("host_process", "docker_exec", "ollama"):
            if component.type == "ollama" and key in self._started and not component.get("stop_with_profile", False):
                return
            await self.pm.stop(key)
            if component.type == "host_process":
                await self._kill_pid_file(component)
            self._started.discard(key)
            return

    async def start_profile(self, profile_id: str) -> bool:
        profile = self.settings.profiles.get(profile_id)
        if profile is None:
            self.log("macbots", f"профиль {profile_id} не найден")
            return False
        if profile.planned:
            self.log("macbots", f"{profile_id}: ещё не реализован")
            return False
        self.log("macbots", f"Старт {profile_id}: {profile.title or profile_id}")
        self._status_cache: dict[str, Status] = {}
        for result in await check_all(self.settings):
            self._status_cache[result.key] = result.status
        started: list[str] = []
        for key in profile.start:
            ok = await self.start_component(key)
            if not ok:
                self.log("macbots", f"{key}: старт не удался, откатываю запущенные компоненты")
                await self._stop_keys(started)
                return False
            started.append(key)
            self._status_cache[key] = await self._check(key)
        self.log("macbots", f"{profile_id} запущена")
        return True

    async def _stop_keys(self, keys: list[str]) -> None:
        for key in reversed(keys):
            try:
                await self.stop_component(key)
            except Exception as exc:
                self.log("macbots", f"{key}: ошибка остановки: {type(exc).__name__}: {exc}")

    async def stop_profile(self, profile_id: str, *, compose_down: bool = True) -> None:
        profile = self.settings.profiles.get(profile_id)
        if profile is None:
            return
        self.log("macbots", f"Остановка {profile_id}")
        keys = [key for key in profile.start if key in self.settings.components]
        await self._stop_keys(keys)
        if compose_down and "container" in profile.start and "container" not in self._started:
            self.log("macbots", "контейнер не запускался macbots — оставляю как есть")

    async def run_tests(self, names: list[str]) -> list[dict[str, str]]:
        results: list[dict[str, str]] = []
        for name in names:
            test = self.settings.tests.get(name)
            if not test:
                results.append({"name": name, "status": "fail", "detail": "тест не описан"})
                continue
            test_type = test.get("type")
            if test_type == "component":
                component_key = str(test.get("component"))
                result = await check_component(self.settings, component_key, self._component(component_key))
                status = "ok" if result.status in (Status.OK, Status.RUNNING) else ("warn" if result.status == Status.WARN else "fail")
                results.append({"name": name, "status": status, "detail": result.detail})
            elif test_type == "ros_topics":
                health = {"type": "ros_topics", "topics": test.get("topics", [])}
                component = ComponentConfig(type="docker_exec", health=health)
                result = await check_component(self.settings, name, component)
                status = "ok" if result.status in (Status.OK, Status.RUNNING) else ("warn" if result.status == Status.WARN else "fail")
                results.append({"name": name, "status": status, "detail": result.detail})
            elif test_type == "ros_action":
                health = {"type": "ros_action", "action": test.get("action")}
                component = ComponentConfig(type="docker_exec", health=health)
                result = await check_component(self.settings, name, component)
                status = "ok" if result.status in (Status.OK, Status.RUNNING) else ("warn" if result.status == Status.WARN else "fail")
                results.append({"name": name, "status": status, "detail": result.detail})
            elif test_type == "docker_exec":
                script = test.get("script")
                if not script or self.settings.docker is None:
                    results.append({"name": name, "status": "fail", "detail": "нет script/docker"})
                    continue
                code = await self._stream(
                    [
                        "docker",
                        "compose",
                        "exec",
                        "-T",
                        self.settings.docker.service,
                        "bash",
                        "-lc",
                        str(script),
                    ],
                    cwd=self._compose_cwd(),
                    env=docker_env(self.settings),
                    component="tests",
                    timeout=300.0,
                )
                results.append({"name": name, "status": "ok" if code == 0 else "fail", "detail": "ok" if code == 0 else f"exit {code}"})
            else:
                results.append({"name": name, "status": "fail", "detail": f"неизвестный тип теста: {test_type}"})
        return results
