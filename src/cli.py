"""Command-line interface for Power & Battery Optimizer.

Subcommands:
    monitor   — start real-time monitoring (console dashboard)
    analyze   — analyze stored battery data and show drain report
    optimize  — run full analysis and show recommendations
    report    — generate a detailed report (text / json / html)
    plans     — list and analyze power plans
    wake-sources — show wake source analysis
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from datetime import datetime
from typing import List, Optional

try:
    from rich.console import Console
    from rich.table import Table
    from rich.panel import Panel
    from rich.text import Text
    _RICH_AVAILABLE = True
except ImportError:
    _RICH_AVAILABLE = False

from src.monitor.battery_monitor import BatteryMonitor, BatterySnapshot
from src.monitor.power_state_monitor import PowerStateMonitor
from src.monitor.process_power import ProcessPowerMonitor
from src.monitor.wake_source_tracker import WakeSourceTracker
from src.analyzer.drain_analyzer import DrainAnalyzer
from src.analyzer.power_profile import PowerProfiler
from src.analyzer.efficiency_scorer import EfficiencyScorer
from src.optimizer.recommendation_engine import RecommendationEngine
from src.optimizer.process_optimizer import ProcessOptimizer
from src.optimizer.power_plan_manager import PowerPlanManager
from src.storage.power_db import PowerDatabase

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_console = Console() if _RICH_AVAILABLE else None


def _print(msg: str) -> None:
    """Print via rich Console when available, else plain print."""
    if _console:
        _console.print(msg)
    else:
        print(msg)


def _make_bar(percent: float, width: int = 24) -> str:
    """Create a simple text progress bar."""
    filled = int(width * percent / 100)
    return "\u2588" * filled + "\u2591" * (width - filled)


# ---------------------------------------------------------------------------
# Subcommand handlers
# ---------------------------------------------------------------------------

def cmd_monitor(args: argparse.Namespace) -> None:
    """Real-time battery & power state monitoring."""
    db = PowerDatabase(args.db_path)
    battery_mon = BatteryMonitor(interval_seconds=args.interval)
    power_mon = PowerStateMonitor()
    proc_mon = ProcessPowerMonitor()

    _print("[bold]Starting real-time monitoring...[/bold]" if _RICH_AVAILABLE
           else "Starting real-time monitoring...")
    _print(f"Interval: {args.interval}s | Duration: {args.duration or 'unlimited'}s\n")

    start = time.time()
    try:
        while True:
            snap = battery_mon.take_snapshot()
            pstate = power_mon.take_snapshot(cpu_interval=0.5)
            top_procs = proc_mon.get_top_processes(n=5)

            if snap:
                db.store_snapshot(snap)
                if _RICH_AVAILABLE and _console:
                    panel_lines = [
                        f"  Battery Level:   {snap.percent:.0f}%  {_make_bar(snap.percent)}",
                        f"  Status:          {'Charging' if snap.is_charging else 'Discharging'}",
                        f"  Drain Rate:      {abs(snap.drain_rate * 60):.1f}% / hour",
                        f"  Est. Remaining:  {_format_minutes(snap.estimated_minutes_remaining)}",
                        f"  Power Plan:      {pstate.active_plan}",
                        f"  CPU Frequency:   {pstate.cpu_freq_current:.0f} MHz / {pstate.cpu_freq_max:.0f} MHz",
                        f"  CPU State:       {pstate.estimated_power_state} ({pstate.cpu_utilization:.0f}% utilization)",
                    ]
                    _console.print(Panel("\n".join(panel_lines),
                                         title="Battery Monitor \u2014 Live Dashboard"))
                else:
                    print(f"[{snap.timestamp:%H:%M:%S}] "
                          f"{snap.percent:.0f}% | "
                          f"{'Charging' if snap.is_charging else 'Discharging'} | "
                          f"Drain: {abs(snap.drain_rate * 60):.1f}%/hr | "
                          f"Plan: {pstate.active_plan} | "
                          f"CPU: {pstate.cpu_utilization:.0f}% ({pstate.estimated_power_state})")

                if args.verbose and top_procs:
                    _print("\nTop processes by power impact:")
                    for p in top_procs:
                        _print(f"  {p.name:<30} CPU:{p.cpu_percent:5.1f}%  Score:{p.power_impact_score:.1f}")

            if args.duration and (time.time() - start) >= args.duration:
                break
            time.sleep(args.interval)
    except KeyboardInterrupt:
        _print("\nMonitoring stopped.")
    finally:
        db.close()


def cmd_analyze(args: argparse.Namespace) -> None:
    """Analyze stored battery data."""
    db = PowerDatabase(args.db_path)
    hours = (args.duration or 14400) / 3600
    snapshots = db.get_drain_history(hours=int(hours))
    db.close()

    if not snapshots:
        _print("No battery data found. Run 'monitor' first to collect data.")
        return

    analyzer = DrainAnalyzer()
    report = analyzer.analyze(snapshots)

    _print("\n--- Drain Analysis Report ---")
    _print(f"Average Drain Rate:  {report.average_drain_rate:.1f}% / hour")
    _print(f"Peak Drain Rate:     {report.peak_drain_rate:.1f}% / hour"
           + (f" (at {report.peak_drain_time:%H:%M})" if report.peak_drain_time else ""))
    _print(f"Est. Battery Life:   {report.estimated_battery_life_hours:.1f} hours")
    _print(f"Snapshots Analyzed:  {report.total_snapshots}")
    _print(f"Duration:            {report.analysis_duration_minutes:.0f} minutes")

    if report.anomalies:
        _print(f"\nAnomalies Detected: {len(report.anomalies)}")
        for ts, drop in report.anomalies:
            _print(f"  {ts:%H:%M} — sudden {drop:.1f}% drop")

    if report.drain_by_hour:
        _print("\nHourly Breakdown:")
        for hour, rate in report.drain_by_hour.items():
            bar = "\u2593" * min(int(rate), 20) + "\u2591" * max(0, 20 - int(rate))
            _print(f"  {hour}  {rate:5.1f}%/hr  {bar}")


def cmd_optimize(args: argparse.Namespace) -> None:
    """Run full analysis and display recommendations."""
    db = PowerDatabase(args.db_path)
    snapshots = db.get_drain_history(hours=4)

    battery_mon = BatteryMonitor()
    snap = battery_mon.take_snapshot()
    power_mon = PowerStateMonitor()
    pstate = power_mon.take_snapshot(cpu_interval=0.5)
    proc_mon = ProcessPowerMonitor()
    top_procs = proc_mon.get_top_processes(n=10)
    wake_tracker = WakeSourceTracker()
    wake_events = wake_tracker.get_wake_timers()

    # Efficiency scoring
    bg_cpu = sum(p.cpu_percent for p in top_procs if p.is_background)
    scorer = EfficiencyScorer()
    drain_analyzer = DrainAnalyzer()
    drain_report = drain_analyzer.analyze(snapshots)

    efficiency = scorer.score(
        drain_rate_per_hour=drain_report.average_drain_rate,
        avg_cpu_percent=pstate.cpu_utilization,
        background_cpu_total=bg_cpu,
        wakes_per_hour=wake_tracker.get_wake_frequency(),
        current_freq_mhz=pstate.cpu_freq_current,
        max_freq_mhz=pstate.cpu_freq_max,
        cpu_utilization=pstate.cpu_utilization,
        power_plan=pstate.active_plan,
    )

    _print(f"\n--- Efficiency Score: {efficiency.overall_score:.0f}/100 ({efficiency.status}) ---\n")
    _print("Component Scores:")
    for comp, score in efficiency.component_scores.items():
        _print(f"  {comp:<25} {score:.0f}/100")

    # Recommendations
    profiler = PowerProfiler()
    workload = profiler.classify_workload(pstate.cpu_utilization)
    engine = RecommendationEngine()
    recs = engine.generate(
        report=efficiency,
        top_processes=top_procs,
        wake_events=wake_events,
        active_plan=pstate.active_plan,
        workload_class=workload,
        battery_percent=snap.percent if snap else 100.0,
    )

    if recs:
        _print("\n--- Recommendations ---")
        for rec in recs:
            _print(f"\n[{rec.severity.value}] {rec.category.value}: {rec.description}")
            _print(f"       Action: {rec.action}")
            if rec.estimated_impact_minutes > 0:
                _print(f"       Est. impact: +{rec.estimated_impact_minutes:.0f} min battery life")

    # Store results
    db.store_efficiency_score(
        overall_score=efficiency.overall_score,
        component_scores=json.dumps(efficiency.component_scores),
        status=efficiency.status,
        recommendations=json.dumps([r.description for r in recs]),
    )
    db.close()


def cmd_report(args: argparse.Namespace) -> None:
    """Generate a detailed report in the requested format."""
    db = PowerDatabase(args.db_path)
    snapshots = db.get_drain_history(hours=24)
    wake_events = db.query_wake_events()
    db.close()

    analyzer = DrainAnalyzer()
    drain = analyzer.analyze(snapshots)

    report_data = {
        "generated_at": datetime.now().isoformat(),
        "drain_analysis": drain.to_dict(),
        "total_snapshots": len(snapshots),
        "wake_events": [e.to_dict() for e in wake_events],
    }

    fmt = args.format
    if fmt == "json":
        print(json.dumps(report_data, indent=2))
    elif fmt == "html":
        _print_html_report(report_data)
    else:
        _print("\n=== Power & Battery Report ===")
        _print(f"Generated: {report_data['generated_at']}")
        _print(f"\nDrain Analysis:")
        for key, val in drain.to_dict().items():
            _print(f"  {key}: {val}")
        _print(f"\nWake Events: {len(wake_events)}")
        for evt in wake_events[:10]:
            _print(f"  [{evt.category.value}] {evt.source} — {evt.description}")


def cmd_plans(args: argparse.Namespace) -> None:
    """List and analyze power plans."""
    manager = PowerPlanManager()
    plans = manager.list_plans()

    if not plans:
        _print("No power plans found (powercfg may require elevation).")
        return

    _print("\n--- Windows Power Plans ---\n")
    for plan in plans:
        marker = " * (active)" if plan.is_active else ""
        _print(f"  {plan.name}{marker}")
        _print(f"    GUID: {plan.guid}")

        analysis = manager.analyze_plan(plan.name)
        for key in ("profile", "cpu_policy", "sleep_policy", "best_for", "battery_impact"):
            if key in analysis:
                _print(f"    {key}: {analysis[key]}")
        _print("")


def cmd_wake_sources(args: argparse.Namespace) -> None:
    """Show wake source analysis."""
    tracker = WakeSourceTracker()

    _print("\n--- Wake Source Analysis ---\n")

    _print("Active Wake Timers:")
    timers = tracker.get_wake_timers()
    if timers:
        for evt in timers:
            _print(f"  [{evt.category.value}] {evt.source}")
            _print(f"    {evt.description}")
    else:
        _print("  No active wake timers found.\n")

    _print("\nLast Wake Source:")
    last = tracker.get_last_wake()
    if last:
        _print(f"  [{last.category.value}] {last.source}")
        _print(f"  {last.description}")
    else:
        _print("  Unable to determine last wake source.")


# ---------------------------------------------------------------------------
# Report helpers
# ---------------------------------------------------------------------------

def _format_minutes(minutes: float) -> str:
    """Format a minute value as 'Xh Ym'."""
    if minutes < 0:
        return "N/A (plugged in)"
    h = int(minutes // 60)
    m = int(minutes % 60)
    return f"{h}h {m}m"


def _print_html_report(data: dict) -> None:
    """Print a minimal HTML report to stdout."""
    drain = data.get("drain_analysis", {})
    html = f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>Power &amp; Battery Report</title>
<style>
  body {{ font-family: Segoe UI, sans-serif; margin: 2em; }}
  h1 {{ color: #0078d4; }}
  table {{ border-collapse: collapse; margin: 1em 0; }}
  th, td {{ border: 1px solid #ccc; padding: 6px 12px; text-align: left; }}
  th {{ background: #f0f0f0; }}
</style></head>
<body>
<h1>Power &amp; Battery Report</h1>
<p>Generated: {data['generated_at']}</p>
<h2>Drain Analysis</h2>
<table>
  <tr><th>Metric</th><th>Value</th></tr>
  <tr><td>Average Drain Rate</td><td>{drain.get('average_drain_rate', 'N/A')}% / hour</td></tr>
  <tr><td>Peak Drain Rate</td><td>{drain.get('peak_drain_rate', 'N/A')}% / hour</td></tr>
  <tr><td>Est. Battery Life</td><td>{drain.get('estimated_battery_life_hours', 'N/A')} hours</td></tr>
  <tr><td>Snapshots</td><td>{drain.get('total_snapshots', 0)}</td></tr>
  <tr><td>Anomalies</td><td>{len(drain.get('anomalies', []))}</td></tr>
</table>
<h2>Wake Events ({len(data.get('wake_events', []))})</h2>
<ul>"""
    for evt in data.get("wake_events", [])[:20]:
        html += f"\n  <li>[{evt['category']}] {evt['source']} &mdash; {evt['description']}</li>"
    html += """
</ul>
</body></html>"""
    print(html)


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    """Construct the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="power-optimizer",
        description="Power & Battery Optimizer — monitor, analyze, and optimize Windows power consumption.",
    )
    parser.add_argument(
        "--db-path",
        default="power_optimizer.db",
        help="Path to the SQLite database (default: power_optimizer.db).",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Enable verbose output.",
    )

    sub = parser.add_subparsers(dest="command", help="Available commands")

    # monitor
    mon = sub.add_parser("monitor", help="Start real-time monitoring.")
    mon.add_argument("--interval", type=int, default=30, help="Seconds between readings (default: 30).")
    mon.add_argument("--duration", type=int, default=None, help="Total monitoring duration in seconds.")

    # analyze
    ana = sub.add_parser("analyze", help="Analyze stored battery data.")
    ana.add_argument("--duration", type=int, default=None, help="Analysis window in seconds (default: 4 hours).")

    # optimize
    sub.add_parser("optimize", help="Run full analysis and show recommendations.")

    # report
    rep = sub.add_parser("report", help="Generate a detailed report.")
    rep.add_argument("--format", choices=["text", "json", "html"], default="text", help="Output format.")

    # plans
    sub.add_parser("plans", help="List and analyze Windows power plans.")

    # wake-sources
    sub.add_parser("wake-sources", help="Show wake source analysis.")

    return parser


def main(argv: Optional[List[str]] = None) -> None:
    """Entry point for the CLI."""
    parser = build_parser()
    args = parser.parse_args(argv)

    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(level=log_level, format="%(levelname)s: %(message)s")

    dispatch = {
        "monitor": cmd_monitor,
        "analyze": cmd_analyze,
        "optimize": cmd_optimize,
        "report": cmd_report,
        "plans": cmd_plans,
        "wake-sources": cmd_wake_sources,
    }

    handler = dispatch.get(args.command)
    if handler:
        handler(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
