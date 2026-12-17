<div align="center">

# macbots

**Terminal UI orchestrator for macOS robotics and AI stacks.**

Check, start, stop, inspect logs, run smoke tests, and drive a simulated robot from one keyboard-first TUI.

[![CI](https://github.com/vmkadrov/macbots/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/vmkadrov/macbots/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Textual 8](https://img.shields.io/badge/TUI-Textual%208-00A8A8?logo=terminal&logoColor=white)](https://textual.textualize.io/)
[![Pydantic 2](https://img.shields.io/badge/config-Pydantic%202-E92063?logo=pydantic&logoColor=white)](https://docs.pydantic.dev/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Platform: macOS](https://img.shields.io/badge/platform-macOS-lightgrey?logo=apple&logoColor=white)](https://www.apple.com/macos/)
[![Status: alpha](https://img.shields.io/badge/status-alpha-orange)](https://github.com/vmkadrov/macbots/releases)

<img src="docs/assets/tui.png" alt="macbots TUI showing a running Lab 1 profile with Webots, ROS 2, Nav2, Ollama and Lichtblick" width="100%">

</div>

`macbots` is a small, reusable Python library for orchestrating a local robotics stack on macOS. It is built around a declarative `macbots.yaml` file, generic component checks, a lifecycle controller, and a Textual TUI. It is intentionally **not** an installer: missing components are reported with the required version and an install hint instead of being downloaded or built behind your back.

---

## Why macbots

A robotics demo usually spans several moving parts at once:

- Webots running natively on macOS;
- a Docker container with ROS 2 Jazzy, `webots_ros2`, Nav2 and Foxglove Bridge;
- a host-side simulation server;
- Ollama serving a local LLM;
- Lichtblick as a native macOS viewer;
- a teleop bridge publishing `/cmd_vel`.

`macbots` turns that collection into a configured stack with a single start/stop lifecycle, health checks, tests and logs. Project-specific names, paths, versions and launch scripts live in YAML, not inside the library.

## Highlights

- **Declarative configuration** — components, profiles, tests and install hints live in `macbots.yaml`; user overrides live in `~/.config/macbots/settings.yaml`.
- **Keyboard-first TUI** — live component table, profile selector, start/stop controls, logs and test results in one terminal window.
- **Health-aware lifecycle** — starts in order and waits for readiness using ROS topics, ROS actions, processes or TCP ports.
- **Explicit opt-in builds** — Docker image and ROS workspace builds are defined as build targets and run only through `macbots build [TARGET ...]`.
- **Safe by policy** — never installs packages, never pulls Docker images or Ollama models, and runs `docker compose up` with `--no-build`.
- **Useful failure output** — every missing component reports what is wrong and what version/command is needed.
- **Teleop built in** — arrow keys send UDP command packets to a thin ROS bridge.
- **Testable** — settings, providers and lifecycle are plain Python modules; `pytest` covers configuration loading.
- **macOS-native pieces** — launches Webots, Docker Desktop and Lichtblick as native applications, while ROS services run in Docker.

## Screenshots

### Main TUI

<img src="docs/assets/tui.png" alt="macbots TUI: component status, profile selector and logs" width="100%">

### Teleop screen

<p align="center">
  <img src="docs/assets/teleop.png" alt="macbots teleop screen with direction, speed and UDP port" width="78%">
</p>

## Quick start

### Requirements

- macOS
- Python 3.11+
- Docker Desktop (for Docker-based components)
- Optional: Webots R2027a, Ollama with a local model, Lichtblick

`macbots` itself has no OS-specific Python dependencies. The components it starts can be macOS applications, host processes or Docker Compose services.

### Install from GitHub

Until a PyPI release is available, install directly from the repository:

```bash
uv add "macbots @ git+https://github.com/vmkadrov/macbots.git"
```

or:

```bash
pip install "git+https://github.com/vmkadrov/macbots.git"
```

### Run

```bash
macbots --config path/to/macbots.yaml
```

Check components without opening the TUI:

```bash
macbots --config path/to/macbots.yaml --check
```

Show the installed version:

```bash
macbots --version
```

### Explicit builds

Builds are never triggered by checks, profiles or `macbots` startup. They are separate manual commands:

```bash
# Build a specific target from macbots.yaml
macbots --config path/to/macbots.yaml build workspace

# Rebuild the Docker image explicitly
macbots --config path/to/macbots.yaml build image

# Run all configured build targets in order
macbots --config path/to/macbots.yaml build
```

`docker_exec` build targets run inside an already running container; start the relevant profile or container first. `command` targets run on the host with `paths.project_root` as the default working directory.

### Local development

```bash
git clone https://github.com/vmkadrov/macbots.git
cd macbots
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# From a project that has its own macbots.yaml:
macbots --config ../macbots.yaml
```

Or run directly from the source tree:

```bash
PYTHONPATH=src python -m macbots --config ../macbots.yaml
```

## How it works

```mermaid
flowchart LR
    YAML["macbots.yaml"] --> Settings["Pydantic Settings"]
    Settings --> Checks["Component checks"]
    Settings --> Profile["Profile start list"]
    Checks --> TUI["Textual TUI"]
    Profile --> Lifecycle["WorkflowController"]
    Lifecycle --> Docker["Docker Desktop / Compose"]
    Lifecycle --> Host["Host processes"]
    Lifecycle --> Apps["macOS applications"]
    Lifecycle --> Ollama["Ollama"]
    Docker --> ROS["ROS 2 / Webots / Nav2"]
    TUI --> Teleop["UDP Teleop"]
    Teleop --> Bridge["teleop_bridge"]
    Bridge --> ROS
```

The TUI does not contain robotics logic. It renders the settings, calls `check_all()` for status, and delegates start/stop/tests to `WorkflowController`.

## Component model

Each top-level entry under `components:` has a `type` that selects a checker and, for lifecycle-capable types, a start/stop strategy.

| `type` | What it checks | Can start/stop |
| --- | --- | --- |
| `macos_app` | Path exists and/or app process is running | Starts with `open -a`, stops the app |
| `port` | TCP port is listening on localhost | Check only |
| `host_process` | Process/port health for a host command | Starts the command, terminates PID, cleans PID file |
| `path_exists` | A workspace or generated file exists | Check only |
| `docker_desktop` | Docker daemon is reachable | Starts Docker Desktop if needed |
| `docker_image` | A local Docker image exists | Check only; never builds or pulls |
| `docker_container` | Container state | `docker compose up -d --no-build` / `down` |
| `docker_process` | Process pattern inside the container | Check only |
| `docker_exec` | Long-running command inside the container with `health` | Runs script in container, stops process |
| `ros_env` | ROS distro, packages and package versions | Check only |
| `ros_topics` | Required ROS 2 topics are listed | Check only |
| `ros_action` | Required ROS 2 action is listed | Check only |
| `ollama` | Ollama API and model availability | Starts `ollama serve` if the model is already on disk |

`docker_exec` components accept a `health` block using one of:

- `ros_topics` — wait until all listed topics appear;
- `ros_action` — wait until an action appears;
- `process` — wait until a process pattern is visible in the container.

Every component can define `install:` with `text`, `url` and `commands`. These are shown as hints when a check is `WARN` or `FAIL`; they are never executed automatically.

## Configuration

`macbots.yaml` describes the project stack:

```yaml
version: 1

paths:
  project_root: /Users/me/robotics-project
  docker_compose: docker-compose.yml
  local_server_script: host/local_simulation_server.py
  shared_dir: .webots_shared
  logs_dir: data/logs/macbots
  webots_pid_file: .webots_shared/webots.pid

ros:
  distro: jazzy
  setup_container: /opt/ros/jazzy/setup.bash
  workspace_container: /workspace/ros_ws
  workspace_setup_container: /workspace/ros_ws/install/setup.bash
  domain_id: "30"

docker:
  service: ros
  container: cognitive-ros
  image: cog-arch-2026-ros:latest

components:
  webots:
    type: macos_app
    name: Webots R2027a
    path: /Applications/Webots.app
    version_file: Contents/Resources/version.txt
    required_version: R2027a
    install:
      text: "Install Webots R2027a"
      url: https://github.com/cyberbotics/webots/releases/tag/R2027a

  container:
    type: docker_container
    name: ROS container
    container: cognitive-ros
    service: ros
    image: cog-arch-2026-ros:latest
    stop_mode: down
    install:
      text: "Start the container manually"
      commands:
        - "docker compose up -d ros"

  local_server:
    type: host_process
    name: Local server :2000
    command:
      - "{python}"
      - "host/local_simulation_server.py"
      - "2000"
    env:
      WEBOTS_HOME: /Applications/Webots.app
      WEBOTS_PID_FILE: "{project_root}/.webots_shared/webots.pid"
    pid_file: .webots_shared/webots.pid
    health:
      type: port
      port: 2000

  phase0:
    type: docker_exec
    name: Phase 0 launch
    script: >
      source /opt/ros/jazzy/setup.bash &&
      source /workspace/ros_ws/install/setup.bash &&
      exec ros2 launch cognitive_architecture phase0.launch.py
    health:
      type: ros_topics
      topics: [/clock, /scan, /odom, /tf]
    start_timeout: 90

  ollama:
    type: ollama
    name: Ollama + model
    url: http://localhost:11434
    model: qwen2.5:1.5b
    binary: ollama
    command: ["ollama", "serve"]
    models_dir: ~/.ollama/models
    start_timeout: 30
    stop_with_profile: true

profiles:
  phase0:
    title: "Phase 0 — Webots + ROS 2"
    start:
      - docker_desktop
      - container
      - workspace
      - local_server
      - phase0
      - foxglove
      - teleop
      - lichtblick
    tests:
      - webots
      - smoke

build:
  image:
    title: Docker image
    type: command
    command: ["docker", "compose", "build", "ros"]
    timeout: 1800

  workspace:
    title: ROS workspace
    type: docker_exec
    script: >
      source /opt/ros/jazzy/setup.bash &&
      cd /workspace/ros_ws &&
      colcon build --symlink-install
    timeout: 900

tests:
  webots:
    type: component
    component: webots
  smoke:
    type: ros_topics
    topics:
      - /clock
      - /scan
      - /odom
      - /tf
```

### Build targets

Build targets live in a top-level `build:` mapping. They are never run implicitly; only `macbots build [TARGET ...]` executes them.

| Field | Description |
| --- | --- |
| `type` | `docker_exec` (run a script inside a running Compose service) or `command` (run a host command) |
| `title` / `description` | Human-readable labels printed in build logs |
| `script` | Shell script for `docker_exec` targets |
| `command` | Argument list for `command` targets |
| `service` | Compose service for `docker_exec` (defaults to `docker.service`) |
| `cwd` | Working directory, resolved relative to `paths.project_root` |
| `env` | Extra environment variables; supports placeholders |
| `timeout` | Timeout in seconds (default `600`) |

```yaml
build:
  image:
    title: Docker image
    type: command
    command: ["docker", "compose", "build", "ros"]
    timeout: 1800

  workspace:
    title: ROS workspace
    type: docker_exec
    script: >
      source /opt/ros/jazzy/setup.bash &&
      cd /workspace/ros_ws &&
      colcon build --symlink-install
    timeout: 900
```

- `macbots build` runs all configured targets in declaration order.
- `macbots build workspace` runs only the named target.
- `docker_exec` targets require the container to be running; they are never started automatically.
- `command` targets receive Compose-compatible environment variables (`HOST_SHARED_DIR`, `ROS_DOMAIN_ID`) and support `{python}` / `{project_root}` placeholders.

### Config locations and precedence

```text
CLI flags > environment > project config > user config > defaults
```

- Project config: `macbots.yaml` in the project root (or pass `--config path/to/file.yaml`).
- User config: `~/.config/macbots/settings.yaml` or `MACBOTS_USER_CONFIG`.
- Auto-discovery: walks from the current directory upward looking for `macbots.yaml` or `.macbots.yaml`, then falls back to the user config.
- Environment: `MACBOTS_CONFIG` points to a config file; `MACBOTS_USER_CONFIG` overrides the user config path.

### Placeholders

String values in component commands, build commands/scripts and `env` support:

| Placeholder | Expands to |
| --- | --- |
| `{python}` | Current Python interpreter (`sys.executable`) |
| `{project_root}` | Resolved `paths.project_root` |

### Profiles and tests

A profile is an ordered start list plus an optional test list:

```yaml
profiles:
  lab1:
    title: "Lab 1 — ACT-R + LLM + Nav2"
    start:
      - docker_desktop
      - container
      - workspace
      - local_server
      - phase0
      - nav2
      - foxglove
      - teleop
      - ollama
      - lichtblick
    tests:
      - webots
      - smoke
      - nav2

  lab2:
    title: "Lab 2 — LQG / MPC"
    planned: true
    start: []
    tests: []
```

Tests are either `component` checks or ROS-level checks (`ros_topics`, `ros_action`, `docker_exec`):

```yaml
tests:
  webots:
    type: component
    component: webots

  smoke:
    type: ros_topics
    topics: [/clock, /scan, /odom, /tf]

  nav2:
    type: ros_action
    action: /navigate_to_pose
```

## TUI keybindings

| Key | Action |
| --- | --- |
| `s` | Start the selected profile |
| `x` | Stop the selected profile |
| `c` | Re-check all components |
| `t` | Run the selected profile's tests |
| `m` | Open the teleop screen |
| `v` | Start the configured viewer component |
| `q` | Stop the current profile and quit |

### Teleop screen

| Input | Action |
| --- | --- |
| Arrow keys | Drive forward / backward / turn |
| `Space` | Stop |
| `w` / `s` | Increase / decrease linear speed |
| `d` / `a` | Increase / decrease angular speed |
| `Esc` / `q` | Leave teleop |

Teleop sends UDP packets to `127.0.0.1:<udp_port>` (default `8767`). The port is read from the `teleop` component's `udp_port` setting.

## Safety and non-goals

- `macbots` **never installs** system packages, Python packages, applications, Docker images or Ollama models.
- `macbots` **never builds implicitly**: Docker images and ROS workspaces are built only by an explicit `macbots build [TARGET ...]` command.
- `macbots` startup, component checks, profiles and `docker compose up` never invoke a build.
- Missing Docker image → `FAIL` with an install hint; it is not built or pulled.
- `docker compose up` is run with `--no-build`.
- A `docker_exec` build target fails clearly if its container is not running; it does not start a container or profile.
- Ollama is started only when the `ollama` binary and model manifest already exist locally; otherwise the check reports a warning and an install hint.
- For container profiles, `stop_profile` stops the components started by that run and uses `docker compose down` for a container started by `macbots`.
- Logs are written under `paths.logs_dir/<session-id>/`.

## CLI reference

```text
macbots [--config PATH] [--check] [--version]
macbots [--config PATH] build [TARGET ...]
```

| Command / flag | Description |
| --- | --- |
| `--config PATH` | Path to `macbots.yaml` (`MACBOTS_CONFIG` is also supported) |
| `--check` | Print a component status table and exit |
| `--version` | Print the installed version and exit |
| `build` | Explicitly run build targets from `macbots.yaml`; all targets when none are named |
| `build TARGET ...` | Run one or more named build targets |

Exit codes:

| Code | Meaning |
| --- | --- |
| `0` | TUI started/exited normally, `--check` found no required failures, or all builds succeeded |
| `1` | `--check` found a required component in `FAIL` state, or a build target failed/timed out |
| `2` | Configuration could not be loaded, no build targets are configured, or a build target is unknown |

## Development

```text
macbots/
├── src/macbots/
│   ├── cli.py              # CLI entry point
│   ├── models.py           # Status and CheckResult
│   ├── settings.py         # Pydantic settings + YAML loading
│   ├── shell.py            # Shell command/log streaming helpers
│   ├── core/
│   │   ├── builds.py       # Explicit build target runner
│   │   ├── checks.py       # Check registry and component dispatch
│   │   ├── lifecycle.py    # Profile/component lifecycle controller
│   │   └── processes.py    # Managed host subprocesses + logs
│   ├── providers/
│   │   ├── common.py       # Command and Docker helpers
│   │   ├── docker.py       # Docker daemon/container/image/process checks
│   │   ├── host_process.py # Host process/port checks
│   │   ├── macos_app.py    # macOS application checks
│   │   ├── ollama.py       # Ollama API/model checks
│   │   ├── port.py         # TCP port check
│   │   └── ros.py          # ROS environment/topics/action/path checks
│   └── tui/
│       ├── app.py          # Main Textual TUI
│       └── teleop.py       # UDP teleop screen
├── tests/                  # pytest tests
├── docs/assets/            # README screenshots
├── pyproject.toml
└── .github/workflows/ci.yml
```

Run the test suite:

```bash
python -m pytest
```

CI runs on Python 3.12 on Ubuntu and is intentionally independent of macOS, Docker and Webots; the test suite covers configuration loading, build target execution and pure-Python behavior.

## Roadmap

- [x] Explicit `macbots build` command for opt-in image/workspace builds
- [ ] JSON output for `--check` and machine-readable status snapshots
- [ ] Additional provider checks and health types
- [ ] Profile-level command hooks and preflight checks
- [ ] More screenshots and example configurations for multi-container stacks

## Contributing

Issues and pull requests are welcome. For a new provider:

1. Add a checker in `src/macbots/providers/`.
2. Register its `type` in `src/macbots/core/checks.py`.
3. Add start/stop handling in `WorkflowController` if the component has a lifecycle.
4. Document the component in the configuration section above.
5. Run `python -m pytest`.

## License

MIT — see [LICENSE](LICENSE).
