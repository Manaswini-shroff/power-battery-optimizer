# Architecture

## Overview

Power & Battery Optimizer follows a layered architecture with clear separation of concerns:

```
┌─────────────────────────────────────────────────────────┐
│                     CLI Layer (cli.py)                   │
│   Handles argument parsing, user interaction, output     │
│   formatting via rich Console.                           │
├─────────────────────────────────────────────────────────┤
│                                                         │
│  ┌─────────────┐  ┌──────────────┐  ┌────────────────┐ │
│  │   Monitor    │  │   Analyzer   │  │   Optimizer    │ │
│  │  (collect)   │  │  (compute)   │  │  (recommend)   │ │
│  └──────┬──────┘  └──────┬───────┘  └───────┬────────┘ │
│         │                │                   │          │
│         └────────────────┼───────────────────┘          │
│                          │                              │
│                  ┌───────▼───────┐                      │
│                  │    Storage    │                      │
│                  │   (SQLite)    │                      │
│                  └───────────────┘                      │
└─────────────────────────────────────────────────────────┘
```

## Layers

### 1. CLI Layer (`src/cli.py`)

The entry point for all user interaction. Uses `argparse` with subcommands and `rich` for terminal rendering.

**Subcommands:**
| Command | Description |
|---------|-------------|
| `monitor` | Real-time battery & power state dashboard |
| `analyze` | Statistical drain analysis from stored data |
| `optimize` | Full efficiency scoring + recommendations |
| `report` | Generate text/JSON/HTML reports |
| `plans` | List and analyze Windows power plans |
| `wake-sources` | Show wake source analysis |

### 2. Monitor Layer (`src/monitor/`)

Responsible for real-time data collection from the operating system.

| Module | Data Source | Key Class |
|--------|------------|-----------|
| `battery_monitor.py` | `psutil.sensors_battery()` | `BatteryMonitor` |
| `power_state_monitor.py` | `powercfg`, `psutil.cpu_freq()` | `PowerStateMonitor` |
| `process_power.py` | `psutil.process_iter()` | `ProcessPowerMonitor` |
| `wake_source_tracker.py` | `powercfg /waketimers`, `/lastwake` | `WakeSourceTracker` |

Each monitor produces **dataclass snapshots** that are both human-readable and serialisable.

### 3. Analyzer Layer (`src/analyzer/`)

Consumes snapshots from the monitor layer and produces aggregate statistics.

| Module | Purpose |
|--------|---------|
| `drain_analyzer.py` | Average/peak drain rates, hourly breakdown, anomaly detection |
| `power_profile.py` | Build workload profiles (idle/light/heavy), classify current load |
| `efficiency_scorer.py` | Composite 0-100 efficiency score from five weighted components |

### 4. Optimizer Layer (`src/optimizer/`)

Takes analysis results and generates actionable output.

| Module | Purpose |
|--------|---------|
| `recommendation_engine.py` | Prioritised, categorised recommendations |
| `process_optimizer.py` | Per-process power-saving suggestions |
| `power_plan_manager.py` | Plan analysis, comparison, and recommendation |

### 5. Storage Layer (`src/storage/`)

SQLite-backed persistence for all telemetry data.

**Tables:**
- `battery_snapshots` — time-series battery readings
- `power_states` — CPU freq, utilisation, power plan snapshots
- `process_power` — per-process resource usage
- `wake_events` — wake source log
- `efficiency_scores` — historical efficiency scores
- `recommendations` — stored recommendations

## Data Flow

```
System Hardware / OS APIs
        │
        ▼
   Monitor Layer  ──────▶  Storage (SQLite)
        │                        │
        ▼                        ▼
   Analyzer Layer  ◀──── Query historical data
        │
        ▼
   Optimizer Layer
        │
        ▼
   CLI Output (rich / JSON / HTML)
```

## Design Decisions

1. **Dataclasses everywhere** — All data structures are `@dataclass` for clarity, immutability hints, and easy serialisation via `.to_dict()`.

2. **psutil + powercfg** — `psutil` provides cross-platform hardware metrics; `powercfg` supplies Windows-specific power plan and wake timer data.

3. **Weighted scoring model** — The efficiency scorer uses transparent, tunable weights so users understand *why* a score is what it is.

4. **System allowlist** — Process optimisation respects a hardcoded set of system-critical processes that must never be flagged.

5. **SQLite for telemetry** — Lightweight, zero-configuration, single-file storage that works without external services.

6. **Rich console output** — Provides a polished terminal experience with panels, tables, and colour, while gracefully falling back to plain text.

## Testing Strategy

- **Unit tests** mock `psutil` and `subprocess` to avoid hardware dependencies.
- **In-memory SQLite** for storage tests — fast, deterministic, no cleanup.
- **Pytest** with `--cov` for coverage tracking.
- **CI** runs on `windows-latest` across Python 3.9–3.12.
