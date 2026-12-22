"""Tests for src.analyzer.drain_analyzer."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from src.monitor.battery_monitor import BatterySnapshot
from src.analyzer.drain_analyzer import DrainAnalyzer, DrainReport


# ---------- helpers ----------

def _snapshot_series(
    start_percent: float = 100.0,
    drop_per_step: float = 1.0,
    steps: int = 12,
    interval_minutes: int = 5,
    plugged: bool = False,
) -> list:
    """Generate a linear drain series of BatterySnapshots."""
    base_time = datetime(2025, 6, 15, 10, 0, 0)
    snapshots = []
    for i in range(steps):
        pct = start_percent - (drop_per_step * i)
        ts = base_time + timedelta(minutes=interval_minutes * i)
        snapshots.append(
            BatterySnapshot(
                timestamp=ts,
                percent=max(pct, 0),
                is_charging=False,
                power_plugged=plugged,
                drain_rate=drop_per_step / interval_minutes if not plugged else 0.0,
                estimated_minutes_remaining=(pct / (drop_per_step / interval_minutes))
                if not plugged and drop_per_step > 0 else -1,
            )
        )
    return snapshots


# ---------- tests ----------

class TestDrainAnalyzer:
    """Tests for DrainAnalyzer.analyze()."""

    def test_empty_snapshots(self):
        analyzer = DrainAnalyzer()
        report = analyzer.analyze([])
        assert report.total_snapshots == 0
        assert report.average_drain_rate == 0.0

    def test_all_plugged_in(self):
        snaps = _snapshot_series(plugged=True)
        analyzer = DrainAnalyzer()
        report = analyzer.analyze(snaps)
        assert report.total_snapshots == 0  # No discharging snapshots

    def test_linear_drain(self):
        """12 snapshots, 1% drop every 5 min -> 12%/hr drain rate."""
        snaps = _snapshot_series(
            start_percent=100.0,
            drop_per_step=1.0,
            steps=12,
            interval_minutes=5,
        )
        analyzer = DrainAnalyzer()
        report = analyzer.analyze(snaps)

        assert report.total_snapshots == 12
        assert report.average_drain_rate == pytest.approx(12.0, abs=0.5)
        assert report.peak_drain_rate == pytest.approx(12.0, abs=0.5)
        assert report.estimated_battery_life_hours > 0

    def test_anomaly_detection(self):
        """A 7% drop in a 5-minute window should be flagged."""
        base_time = datetime(2025, 6, 15, 10, 0, 0)
        snaps = [
            BatterySnapshot(
                timestamp=base_time,
                percent=80.0,
                is_charging=False,
                power_plugged=False,
                drain_rate=0.2,
                estimated_minutes_remaining=400,
            ),
            BatterySnapshot(
                timestamp=base_time + timedelta(minutes=5),
                percent=73.0,  # 7% drop in 5 min
                is_charging=False,
                power_plugged=False,
                drain_rate=1.4,
                estimated_minutes_remaining=52,
            ),
        ]
        analyzer = DrainAnalyzer()
        report = analyzer.analyze(snaps)

        assert len(report.anomalies) == 1
        assert report.anomalies[0][1] == pytest.approx(7.0, abs=0.1)

    def test_no_anomaly_for_normal_drain(self):
        snaps = _snapshot_series(drop_per_step=0.5, steps=10)
        analyzer = DrainAnalyzer()
        report = analyzer.analyze(snaps)
        assert len(report.anomalies) == 0

    def test_hourly_breakdown_has_entries(self):
        snaps = _snapshot_series(steps=20, interval_minutes=5)
        analyzer = DrainAnalyzer()
        report = analyzer.analyze(snaps)
        assert len(report.drain_by_hour) >= 1

    def test_drain_comparison(self):
        baseline = _snapshot_series(drop_per_step=2.0, steps=10)
        current = _snapshot_series(drop_per_step=1.0, steps=10)
        analyzer = DrainAnalyzer()
        comp = analyzer.drain_comparison(baseline, current)

        assert comp["baseline_rate"] > comp["current_rate"]
        assert comp["improvement_percent"] > 0

    def test_report_to_dict(self):
        snaps = _snapshot_series(steps=6)
        analyzer = DrainAnalyzer()
        report = analyzer.analyze(snaps)
        d = report.to_dict()
        assert "average_drain_rate" in d
        assert "anomalies" in d
        assert isinstance(d["drain_by_hour"], dict)
