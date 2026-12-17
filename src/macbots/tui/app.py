from __future__ import annotations

import time

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, DataTable, Footer, Header, RichLog, Select, Static

from ..core.checks import check_all
from ..core.lifecycle import WorkflowController
from ..core.processes import ProcessManager
from ..models import CheckResult, Status
from ..settings import Settings
from .teleop import TeleopScreen

STATUS_STYLE = {
    Status.UNKNOWN: "dim",
    Status.CHECKING: "cyan",
    Status.OK: "green",
    Status.WARN: "yellow",
    Status.FAIL: "red",
    Status.STARTING: "cyan",
    Status.RUNNING: "bold green",
    Status.STOPPED: "dim",
}


def status_text(status: Status) -> Text:
    return Text(f"● {status.value.upper()}", style=STATUS_STYLE.get(status, "white"))


class MacbotsApp(App[None]):
    TITLE = "macbots"
    SUB_TITLE = "macOS robot / AI stack orchestrator"

    BINDINGS = [
        Binding("c", "check", "Check"),
        Binding("s", "start", "Start"),
        Binding("x", "stop", "Stop"),
        Binding("t", "tests", "Tests"),
        Binding("m", "teleop", "Teleop"),
        Binding("v", "viewer", "Viewer"),
        Binding("q", "quit_app", "Quit"),
    ]

    CSS = """
    Screen {
        layout: vertical;
    }
    #top {
        height: 5;
        padding: 0 1;
    }
    #header-row {
        height: 1;
    }
    #controls {
        height: 3;
        width: 100%;
        align: center middle;
        content-align: center middle;
    }
    #title {
        width: 1fr;
        text-style: bold;
    }
    #state {
        width: 46;
        content-align: right middle;
    }
    #lab-select {
        width: 32;
        height: 3;
    }
    #lab-select SelectCurrent {
        border: round $primary;
        padding: 0 1;
        height: 3;
    }
    #lab-select SelectCurrent Static#label {
        height: 1;
        content-align: left middle;
    }
    #lab-select SelectCurrent .arrow {
        height: 1;
        content-align: center middle;
    }
    #controls Button {
        margin-left: 1;
        height: 3;
        content-align: center middle;
    }
    #btn-check, #btn-start, #btn-tests {
        min-width: 11;
    }
    #btn-stop, #btn-quit {
        min-width: 10;
    }
    #btn-teleop, #btn-viewer {
        min-width: 12;
    }
    #main {
        height: 1fr;
    }
    #left {
        width: 62%;
        border: round $primary;
    }
    #right {
        width: 38%;
        border: round $primary;
    }
    .section {
        height: 1;
        background: $boost;
        padding: 0 1;
        text-style: bold;
    }
    #status {
        height: 1fr;
    }
    #log {
        height: 1fr;
    }
    #footer-status {
        height: 1;
        padding: 0 1;
        background: $boost;
    }
    """

    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self.settings = settings
        self.session_id = time.strftime("%Y%m%d-%H%M%S")
        logs_root = settings.resolve(settings.paths.logs_dir) or settings.paths.project_root / ".macbots" / "logs"
        self.logs_dir = logs_root / self.session_id
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.profiles = settings.profiles
        self._checking = False
        self._busy = False
        self._state = "IDLE"
        self._last_test_text = "Tests: —"
        self._pm = ProcessManager(settings, self.log_line, self.logs_dir)
        self._controller = WorkflowController(settings, self._pm, self.log_line)

    def _viewer_key(self) -> str | None:
        for key, component in self.settings.components.items():
            if component.get("viewer"):
                return key
        return None

    def _viewer_label(self) -> str:
        key = self._viewer_key()
        if not key:
            return "Viewer"
        return key.replace("_", " ").title()

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Vertical(id="top"):
            with Horizontal(id="header-row"):
                yield Static("macbots", id="title")
                yield Static("", id="state")
            with Horizontal(id="controls"):
                yield Select(
                    [(profile.title or profile_id, profile_id) for profile_id, profile in self.profiles.items()],
                    value="phase0" if "phase0" in self.profiles else next(iter(self.profiles), None),
                    allow_blank=False,
                    id="lab-select",
                )
                yield Button("Check", id="btn-check")
                yield Button("Start", id="btn-start", variant="success")
                yield Button("Stop", id="btn-stop", variant="error")
                yield Button("Tests", id="btn-tests")
                yield Button("Teleop", id="btn-teleop")
                yield Button(self._viewer_label(), id="btn-viewer")
                yield Button("Quit", id="btn-quit")
        with Horizontal(id="main"):
            with Vertical(id="left"):
                yield Static("COMPONENTS", classes="section")
                yield DataTable(id="status", zebra_stripes=True, cursor_type="row")
            with Vertical(id="right"):
                yield Static("LOGS", classes="section")
                yield RichLog(id="log", wrap=True, highlight=False, markup=False, max_lines=3000)
        yield Static(self._last_test_text, id="footer-status")
        yield Footer()

    async def on_mount(self) -> None:
        table = self.query_one("#status", DataTable)
        table.add_column("Component", key="component", width=20)
        table.add_column("Status", key="status", width=12)
        table.add_column("Detail", key="detail", width=32)
        for key, component in self.settings.components.items():
            name = str(component.get("name", key))
            table.add_row(name, status_text(Status.UNKNOWN), "", key=key)

        self.log_line("macbots", f"Project: {self.settings.paths.project_root}")
        self.log_line("macbots", f"Logs: {self.logs_dir}")
        self.log_line("macbots", "Profiles: " + ", ".join(self.profiles.keys()))
        self._set_state("IDLE")
        self.set_interval(2.5, self._timer)
        self.run_worker(self._check_worker(), group="checks", exclusive=True)

    def _current_profile_id(self) -> str:
        select = self.query_one("#lab-select", Select)
        value = select.value
        if value is Select.BLANK or value is None:
            return next(iter(self.profiles), "")
        return str(value)

    def _set_state(self, state: str) -> None:
        self._state = state
        profile_id = self._current_profile_id()
        self.query_one("#state", Static).update(f"State: {state} | {profile_id}")

    def _set_last_test(self, text: str) -> None:
        self._last_test_text = text
        self.query_one("#footer-status", Static).update(text)

    def log_line(self, component: str, text: str) -> None:
        try:
            widget = self.query_one("#log", RichLog)
            widget.write(f"[{component}] {text}")
        except Exception:
            pass

    def _apply_checks(self, checks: list[CheckResult]) -> None:
        table = self.query_one("#status", DataTable)
        for check in checks:
            if check.key not in self.settings.components:
                continue
            try:
                table.update_cell(check.key, "status", status_text(check.status))
                table.update_cell(check.key, "detail", check.detail, update_width=True)
            except Exception as exc:
                self.log_line("macbots", f"Не удалось обновить {check.key}: {exc}")

    def _timer(self) -> None:
        if self._checking or self._busy:
            return
        self.run_worker(self._check_worker(), group="checks", exclusive=True)

    async def _check_worker(self, manual: bool = False) -> None:
        if self._checking:
            if manual:
                self.log_line("macbots", "Проверка уже выполняется...")
            return
        self._checking = True
        previous_state = self._state
        if manual:
            self.log_line("macbots", "Проверяю компоненты...")
            if not self._busy:
                self._set_state("CHECKING")
        try:
            checks = await check_all(self.settings)
            self._apply_checks(checks)
            if manual:
                ok = sum(1 for item in checks if item.status == Status.OK)
                running = sum(1 for item in checks if item.status == Status.RUNNING)
                warn = sum(1 for item in checks if item.status == Status.WARN)
                fail = sum(1 for item in checks if item.status == Status.FAIL)
                self.log_line(
                    "macbots",
                    f"Проверка завершена: OK={ok}, RUNNING={running}, WARN={warn}, FAIL={fail}",
                )
                for item in checks:
                    if item.status in (Status.FAIL, Status.WARN):
                        self.log_line("macbots", f"{item.name}: {item.status.value.upper()} — {item.detail}")
                        if item.install_hint:
                            self.log_line("macbots", f"  → {item.install_hint}")
        except Exception as exc:
            self.log_line("macbots", f"Ошибка проверки: {type(exc).__name__}: {exc}")
        finally:
            self._checking = False
            if manual and not self._busy and self._state == "CHECKING":
                self._set_state(previous_state)

    def _start_worker_launcher(self) -> None:
        if self._busy:
            self.log_line("macbots", "Операция уже выполняется")
            return
        profile_id = self._current_profile_id()
        self.run_worker(self._start_worker(profile_id), group="ops", exclusive=True)

    async def _start_worker(self, profile_id: str) -> None:
        self._busy = True
        self._set_state("STARTING")
        try:
            ok = await self._controller.start_profile(profile_id)
            await self._check_worker()
            self._set_state("RUNNING" if ok else "FAILED")
        except Exception as exc:
            self.log_line("macbots", f"Ошибка запуска: {type(exc).__name__}: {exc}")
            self._set_state("FAILED")
        finally:
            self._busy = False

    def _stop_worker_launcher(self) -> None:
        if self._busy:
            self.log_line("macbots", "Операция уже выполняется")
            return
        profile_id = self._current_profile_id()
        self.run_worker(self._stop_worker(profile_id), group="ops", exclusive=True)

    async def _stop_worker(self, profile_id: str) -> None:
        self._busy = True
        self._set_state("STOPPING")
        try:
            await self._controller.stop_profile(profile_id)
            await self._check_worker()
            self._set_state("STOPPED")
        except Exception as exc:
            self.log_line("macbots", f"Ошибка остановки: {type(exc).__name__}: {exc}")
            self._set_state("FAILED")
        finally:
            self._busy = False

    def _tests_worker_launcher(self) -> None:
        if self._busy:
            self.log_line("macbots", "Операция уже выполняется")
            return
        profile_id = self._current_profile_id()
        self.run_worker(self._tests_worker(profile_id), group="ops", exclusive=True)

    async def _tests_worker(self, profile_id: str) -> None:
        profile = self.profiles.get(profile_id)
        if profile is None or not profile.tests:
            self.log_line("macbots", f"Для {profile_id} тесты не заданы")
            return
        self._busy = True
        self._set_state("TESTS")
        try:
            results = await self._controller.run_tests(profile.tests)
            ok = sum(1 for item in results if item["status"] == "ok")
            self._set_last_test(
                f"Tests: {ok}/{len(results)} PASS | "
                + " ".join(f"{item['name']}:{item['status']}" for item in results)
            )
            await self._check_worker()
            self._set_state("READY")
        except Exception as exc:
            self.log_line("macbots", f"Ошибка тестов: {type(exc).__name__}: {exc}")
            self._set_state("FAILED")
        finally:
            self._busy = False

    def _viewer_worker_launcher(self) -> None:
        if self._busy:
            self.log_line("macbots", "Операция уже выполняется")
            return
        self.run_worker(self._viewer_worker(), group="ops", exclusive=True)

    async def _viewer_worker(self) -> None:
        key = self._viewer_key()
        if not key:
            self.log_line("macbots", "Viewer-компонент не описан в настройках")
            return
        self._busy = True
        try:
            ok = await self._controller.start_component(key)
            self.log_line("macbots", f"{key} готов" if ok else f"{key} не запущен")
        except Exception as exc:
            self.log_line("macbots", f"Ошибка запуска {key}: {type(exc).__name__}: {exc}")
        finally:
            self._busy = False

    def _quit_worker_launcher(self) -> None:
        self.run_worker(self._quit_worker(), group="ops", exclusive=True)

    async def _quit_worker(self) -> None:
        self._set_state("STOPPING")
        try:
            await self._controller.stop_profile(self._current_profile_id())
        except Exception as exc:
            self.log_line("macbots", f"Ошибка остановки при выходе: {type(exc).__name__}: {exc}")
        self.exit()

    def action_check(self) -> None:
        if self._busy:
            self.log_line("macbots", "Операция уже выполняется")
            return
        self.run_worker(self._check_worker(manual=True), group="checks", exclusive=True)

    def action_start(self) -> None:
        self._start_worker_launcher()

    def action_stop(self) -> None:
        self._stop_worker_launcher()

    def action_tests(self) -> None:
        self._tests_worker_launcher()

    def action_teleop(self) -> None:
        teleop = self.settings.components.get("teleop")
        max_linear = float(teleop.get("max_linear", 0.22)) if teleop else 0.22
        max_angular = float(teleop.get("max_angular", 1.0)) if teleop else 1.0
        self.push_screen(
            TeleopScreen(
                port=self.settings.teleop_port(),
                max_linear=max_linear,
                max_angular=max_angular,
            )
        )

    def action_viewer(self) -> None:
        self._viewer_worker_launcher()

    def action_quit_app(self) -> None:
        self._quit_worker_launcher()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id or ""
        if button_id == "btn-check":
            self.action_check()
        elif button_id == "btn-start":
            self.action_start()
        elif button_id == "btn-stop":
            self.action_stop()
        elif button_id == "btn-tests":
            self.action_tests()
        elif button_id == "btn-teleop":
            self.action_teleop()
        elif button_id == "btn-viewer":
            self._viewer_worker_launcher()
        elif button_id == "btn-quit":
            self.action_quit_app()

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "lab-select" and not self._busy:
            self._set_state(self._state)


def main(settings: Settings) -> None:
    MacbotsApp(settings).run()
