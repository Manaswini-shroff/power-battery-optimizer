# Power & Battery Optimizer

A comprehensive tool for monitoring, analyzing, and optimizing power consumption on Windows devices. Built to demonstrate deep understanding of Windows power management, hardware-software interaction, and data-driven optimization strategies.

## Key Features

- **Real-time Battery Monitoring** — Track battery percentage, drain/charge rates, and charge cycles with configurable intervals
- **Drain Analysis** — Detect anomalous drain patterns, calculate average/peak drain rates, and compare workload baselines
- **Power Profiles** — Build and classify power consumption profiles for idle, light, and heavy workloads
- **Efficiency Scoring** — Score system power efficiency 0–100 across five weighted components
- **Optimization Recommendations** — Actionable suggestions for processes, power plans, wake timers, display, and more
- **Wake Source Tracking** — Identify and categorize what causes system wake-ups
- **Power Plan Management** — Analyze, compare, and recommend Windows power plans
- **Telemetry Storage** — SQLite-backed historical data for trend analysis

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│                        CLI Layer                        │
│   monitor │ analyze │ optimize │ report │ plans │ wake  │
├─────────────────────────────────────────────────────────┤
│                                                         │
│  ┌─────────────┐  ┌──────────────┐  ┌────────────────┐ │
│  │   Monitor    │  │   Analyzer   │  │   Optimizer    │ │
│  │             │  │              │  │                │ │
│  │ Battery     │  │ Drain        │  │ Recommendation │ │
│  │ PowerState  │  │ PowerProfile │  │ Process        │ │
│  │ Process     │  │ Efficiency   │  │ PowerPlan      │ │
│  │ WakeSource  │  │ Scorer       │  │ Manager        │ │
│  └──────┬──────┘  └──────┬───────┘  └───────┬────────┘ │
│         │                │                   │          │
│         └────────────────┼───────────────────┘          │
│                          │                              │
│                  ┌───────▼───────┐                      │
│                  │    Storage    │                      │
│                  │  (SQLite DB)  │                      │
│                  └───────────────┘                      │
└─────────────────────────────────────────────────────────┘
         │                 │                │
         ▼                 ▼                ▼
   ┌──────────┐    ┌────────────┐   ┌────────────┐
   │  psutil  │    │  powercfg  │   │   Windows  │
   │  (HW)    │    │  (Plans)   │   │   Kernel   │
   └──────────┘    └────────────┘   └────────────┘
```

## Installation

```bash
# Clone the repository
git clone https://github.com/yourusername/power-battery-optimizer.git
cd power-battery-optimizer

# Create a virtual environment (recommended)
python -m venv venv
venv\Scripts\activate

# Install in development mode
pip install -e ".[dev]"
```

## Requirements

- Python 3.9+
- Windows 10/11 (required for powercfg integration)
- psutil, rich, pyyaml

## Usage

### Real-time Battery Monitoring

```bash
# Start monitoring with default 30-second interval
python -m src.cli monitor

# Monitor with custom interval and duration
python -m src.cli monitor --interval 10 --duration 3600
```

**Sample Output:**
```
╔══════════════════════════════════════════════════╗
║          Battery Monitor — Live Dashboard        ║
╠══════════════════════════════════════════════════╣
║  Battery Level:   72%  ████████████████░░░░░░░░  ║
║  Status:          Discharging                    ║
║  Drain Rate:      8.3% / hour                    ║
║  Est. Remaining:  8h 40m                         ║
║  Power Plan:      Balanced                       ║
║  CPU Frequency:   2.4 GHz / 3.8 GHz             ║
║  CPU State:       Light (12% utilization)        ║
╚══════════════════════════════════════════════════╝
```

### Analyze Battery Drain

```bash
# Analyze stored battery data
python -m src.cli analyze

# Analyze last 4 hours
python -m src.cli analyze --duration 14400
```

**Sample Output:**
```
─── Drain Analysis Report ───
Average Drain Rate:  7.2% / hour
Peak Drain Rate:     14.5% / hour (at 14:32)
Est. Battery Life:   13.9 hours (at current rate)
Anomalies Detected:  1 (sudden 6.2% drop at 14:30-14:35)

Hourly Breakdown:
  09:00 — 10:00    5.1% / hour   ▓▓▓░░░░░░░
  10:00 — 11:00    6.8% / hour   ▓▓▓▓░░░░░░
  11:00 — 12:00    8.2% / hour   ▓▓▓▓▓░░░░░
  12:00 — 13:00   12.1% / hour   ▓▓▓▓▓▓▓░░░
```

### Run Optimization

```bash
# Full analysis with recommendations
python -m src.cli optimize
```

**Sample Output:**
```
─── Efficiency Score: 68/100 (Fair) ───

Component Scores:
  Drain vs Workload:   72/100  (40% weight)
  Background Overhead: 55/100  (20% weight)
  Wake Sources:        80/100  (15% weight)
  CPU Freq Mgmt:       65/100  (15% weight)
  Power Plan:          60/100  (10% weight)

─── Recommendations ───
[HIGH] PROCESS: "OneDrive.exe" using 15% CPU in background
       → Consider pausing sync when on battery
       → Est. impact: +45 min battery life

[MEDIUM] POWER_PLAN: Current plan is "High Performance" but
         workload is Light → Switch to "Balanced"
         → Est. impact: +30 min battery life

[LOW] GENERAL: Bluetooth adapter is active with no connected devices
      → Disable when not in use
      → Est. impact: +10 min battery life
```

### Power Plans

```bash
python -m src.cli plans
```

### Wake Sources

```bash
python -m src.cli wake-sources
```

### Generate Report

```bash
# Text report
python -m src.cli report --format text

# JSON report (for integration with other tools)
python -m src.cli report --format json

# HTML report
python -m src.cli report --format html
```

## Running Tests

```bash
# Run all tests
pytest tests/ -v

# Run with coverage
pytest tests/ -v --cov=src --cov-report=term-missing
```

## Project Structure

| Directory | Description |
|-----------|-------------|
| `src/monitor/` | Real-time data collection from battery, CPU, processes, and wake sources |
| `src/analyzer/` | Statistical analysis of drain patterns, power profiles, and efficiency scoring |
| `src/optimizer/` | Recommendation engine, process optimization, and power plan management |
| `src/storage/` | SQLite-backed telemetry storage and retrieval |
| `tests/` | Comprehensive pytest suite with mocked system interfaces |
| `docs/` | Architecture docs, power states guide, optimization strategies |

## Relevant Concepts

This project demonstrates understanding of:

- **Windows Power Management** — Power plans, `powercfg`, Modern Standby (S0ix)
- **CPU Power States** — C-states (idle depth), P-states (frequency scaling)
- **System Sleep States** — S0 (on), S3 (sleep), S4 (hibernate), S5 (off)
- **Battery Life Optimization** — Drain analysis, telemetry-driven recommendations
- **Hardware-Software Interaction** — Reading hardware sensors via OS APIs
- **Sustainability** — Reducing unnecessary energy consumption
- **Data-Driven Engineering** — Profiling, scoring, and trend analysis

## License

MIT License — see [LICENSE](LICENSE) for details.
