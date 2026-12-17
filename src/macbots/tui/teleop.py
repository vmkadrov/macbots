from __future__ import annotations

import json
import socket

from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Static


class TeleopScreen(Screen[None]):
    BINDINGS = [
        Binding("up", "forward", "Вперёд"),
        Binding("down", "backward", "Назад"),
        Binding("left", "turn_left", "Влево"),
        Binding("right", "turn_right", "Вправо"),
        Binding("space", "stop", "Стоп"),
        Binding("w", "speed_up", "Скорость +"),
        Binding("s", "speed_down", "Скорость -"),
        Binding("d", "turn_up", "Поворот +"),
        Binding("a", "turn_down", "Поворот -"),
        Binding("escape", "leave", "Назад"),
        Binding("q", "leave", "Назад"),
    ]

    CSS = """
    TeleopScreen {
        align: center middle;
    }
    #teleop-box {
        width: 72;
        height: 20;
        border: round $primary;
        padding: 1 2;
    }
    #teleop-title {
        text-style: bold;
        content-align: center middle;
        height: 1;
    }
    #teleop-state {
        height: 1fr;
        padding: 1 0;
    }
    """

    def __init__(self, *, port: int, max_linear: float = 0.22, max_angular: float = 1.0) -> None:
        super().__init__()
        self._port = int(port)
        self._max_linear = float(max_linear)
        self._max_angular = float(max_angular)
        self._linear = 0.0
        self._angular = 0.0
        self._speed = min(0.15, self._max_linear)
        self._turn = min(0.5, self._max_angular)
        self._socket: socket.socket | None = None
        self._timer = None

    def compose(self):
        with Vertical(id="teleop-box"):
            yield Static("TELEOP", id="teleop-title")
            yield Static("", id="teleop-state")

    def on_mount(self) -> None:
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._timer = self.set_interval(0.15, self._heartbeat)
        self._update_state()

    def on_unmount(self) -> None:
        self._send(0.0, 0.0)
        if self._timer is not None:
            self._timer.stop()
        if self._socket is not None:
            self._socket.close()
            self._socket = None

    def _send(self, linear: float, angular: float) -> None:
        if self._socket is None:
            return
        payload = json.dumps({'linear': linear, 'angular': angular}).encode('utf-8')
        try:
            self._socket.sendto(payload, ('127.0.0.1', self._port))
        except OSError:
            pass

    def _send_current(self) -> None:
        self._send(self._linear * self._speed, self._angular * self._turn)

    def _heartbeat(self) -> None:
        if self._linear != 0.0 or self._angular != 0.0:
            self._send_current()

    def _update_state(self) -> None:
        if self._linear > 0:
            direction = 'FORWARD'
        elif self._linear < 0:
            direction = 'BACKWARD'
        elif self._angular > 0:
            direction = 'TURN LEFT'
        elif self._angular < 0:
            direction = 'TURN RIGHT'
        else:
            direction = 'STOP'

        text = (
            'Стрелки: вперёд / назад / влево / вправо\n'
            'Space: стоп\n'
            'W / S: скорость + / -\n'
            'D / A: поворот + / -\n'
            'Esc или Q: выйти из телеопа\n\n'
            f'Direction: {direction}\n'
            f'Speed: {self._speed:.2f} m/s\n'
            f'Turn: {self._turn:.2f} rad/s\n'
            f'UDP: 127.0.0.1:{self._port}'
        )
        try:
            self.query_one('#teleop-state', Static).update(text)
        except Exception:
            pass

    def action_forward(self) -> None:
        self._linear = 1.0
        self._angular = 0.0
        self._send_current()
        self._update_state()

    def action_backward(self) -> None:
        self._linear = -1.0
        self._angular = 0.0
        self._send_current()
        self._update_state()

    def action_turn_left(self) -> None:
        self._linear = 0.0
        self._angular = 1.0
        self._send_current()
        self._update_state()

    def action_turn_right(self) -> None:
        self._linear = 0.0
        self._angular = -1.0
        self._send_current()
        self._update_state()

    def action_stop(self) -> None:
        self._linear = 0.0
        self._angular = 0.0
        self._send(0.0, 0.0)
        self._update_state()

    def action_speed_up(self) -> None:
        self._speed = min(self._max_linear, round(self._speed + 0.02, 2))
        self._send_current()
        self._update_state()

    def action_speed_down(self) -> None:
        self._speed = max(0.05, round(self._speed - 0.02, 2))
        self._send_current()
        self._update_state()

    def action_turn_up(self) -> None:
        self._turn = min(self._max_angular, round(self._turn + 0.1, 2))
        self._send_current()
        self._update_state()

    def action_turn_down(self) -> None:
        self._turn = max(0.1, round(self._turn - 0.1, 2))
        self._send_current()
        self._update_state()

    def action_leave(self) -> None:
        self._send(0.0, 0.0)
        self.app.pop_screen()
