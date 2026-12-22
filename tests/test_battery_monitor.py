"""Tests for src.monitor.battery_monitor."""

from __future__ import annotations

from collections import namedtuple
from datetime import datetime, timedelta
from unittest.mock import patch, MagicMock

import pytest

from src.monitor.battery_monitor import BatteryMonitor, BatterySnapshot


# ---------- fixtures & helpers ----------

FakeBattery = namedtuple("FakeBattery", ["percent", "secsleft", "power_plugged"])

POWER_TIME_UNKNOWN = -1
POWER_TIME_UNLIMITED = -2


def _make_snapshot(
    percent: float,
    plugged: bool = False,
    drain_rate: float = 0.0,
    minutes_ago: int = 0,
) -> BatterySnapshot:
    """Helper to build a BatterySnapshot with a relative timestamp."""
    return BatterySnapshot(
        timestamp=datetime.now() - timedelta(minutes=minutes_ago),
        percent=percent,
        is_charging=plugged and percent < 100,
        power_plugged=plugged,
        drain_rate=drain_rate,
        estimated_minutes_remaining=percent / drain_rate if drain_rate > 0 else -1,
    )


# ---------- tests ----------

class TestBatterySnapshot:
    """Unit tests for the BatterySnapshot dataclass."""

    def test_to_dict_has_required_keys(self):
        snap = _make_snapshot(72.0, plugged=False, drain_rate=0.15)
        d = snap.to_dict()
        assert "timestamp" in d
        assert d["percent"] == 72.0
        assert d["is_charging"] is False
        assert d["power_plugged"] is False
        assert d["drain_rate"] == 0.15

    def test_charging_snapshot(self):
        snap = _make_snapshot(50.0, plugged=True)
        assert snap.is_charging is True
        assert snap.power_plugged is True


class TestBatteryMonitor:
    """Unit tests for BatteryMonitor with mocked psutil."""

    @patch("src.monitor.battery_monitor.psutil")
    def test_take_snapshot_returns_snapshot(self, mock_psutil):
        mock_psutil.sensors_battery.return_value = FakeBattery(
            percent=85.0, secsleft=3600, power_plugged=False
        )
        mock_psutil.POWER_TIME_UNLIMITED = POWER_TIME_UNLIMITED
        mock_psutil.POWER_TIME_UNKNOWN = POWER_TIME_UNKNOWN

        mon = BatteryMonitor(interval_seconds=10)
        snap = mon.take_snapshot()

        assert snap is not None
        assert snap.percent == 85.0
        assert snap.power_plugged is False

    @patch("src.monitor.battery_monitor.psutil")
    def test_take_snapshot_no_battery(self, mock_psutil):
        mock_psutil.sensors_battery.return_value = None

        mon = BatteryMonitor()
        snap = mon.take_snapshot()
        assert snap is None

    @patch("src.monitor.battery_monitor.psutil")
    def test_drain_rate_calculation(self, mock_psutil):
        """Two consecutive snapshots should produce a nonzero drain rate."""
        mock_psutil.POWER_TIME_UNLIMITED = POWER_TIME_UNLIMITED
        mock_psutil.POWER_TIME_UNKNOWN = POWER_TIME_UNKNOWN

        mon = BatteryMonitor()

        # First snapshot at 80%
        mock_psutil.sensors_battery.return_value = FakeBattery(
            percent=80.0, secsleft=3600, power_plugged=False
        )
        snap1 = mon.take_snapshot()

        # Simulate time passing (manually set timestamp)
        snap1.timestamp = datetime.now() - timedelta(minutes=10)
        mon._snapshots[-1] = snap1  # replace with adjusted timestamp

        # Second snapshot at 75%
        mock_psutil.sensors_battery.return_value = FakeBattery(
            percent=75.0, secsleft=3000, power_plugged=False
        )
        snap2 = mon.take_snapshot()

        # 5% drop in 10 min -> 0.5 %/min
        assert snap2.drain_rate == pytest.approx(0.5, abs=0.05)

    @patch("src.monitor.battery_monitor.psutil")
    def test_charge_cycle_tracking(self, mock_psutil):
        mock_psutil.POWER_TIME_UNLIMITED = POWER_TIME_UNLIMITED
        mock_psutil.POWER_TIME_UNKNOWN = POWER_TIME_UNKNOWN

        mon = BatteryMonitor()

        # Plugged in
        mock_psutil.sensors_battery.return_value = FakeBattery(
            percent=90.0, secsleft=-2, power_plugged=True
        )
        mon.take_snapshot()
        assert mon.get_charge_cycles() == 0

        # Unplugged → charge cycle
        mock_psutil.sensors_battery.return_value = FakeBattery(
            percent=89.0, secsleft=5000, power_plugged=False
        )
        mon.take_snapshot()
        assert mon.get_charge_cycles() == 1

    @patch("src.monitor.battery_monitor.psutil")
    def test_average_drain_rate(self, mock_psutil):
        mock_psutil.POWER_TIME_UNLIMITED = POWER_TIME_UNLIMITED
        mock_psutil.POWER_TIME_UNKNOWN = POWER_TIME_UNKNOWN

        mon = BatteryMonitor()
        # Insert two discharging snapshots with known drain rates
        mon._snapshots.append(
            BatterySnapshot(
                timestamp=datetime.now() - timedelta(minutes=20),
                percent=80, is_charging=False, power_plugged=False,
                drain_rate=0.3, estimated_minutes_remaining=100,
            )
        )
        mon._snapshots.append(
            BatterySnapshot(
                timestamp=datetime.now() - timedelta(minutes=10),
                percent=77, is_charging=False, power_plugged=False,
                drain_rate=0.5, estimated_minutes_remaining=80,
            )
        )
        assert mon.average_drain_rate == pytest.approx(0.4, abs=0.01)

    def test_clear_history(self):
        mon = BatteryMonitor()
        mon._snapshots.append(_make_snapshot(50.0))
        mon.clear_history()
        assert len(mon.get_snapshots()) == 0

    @patch("src.monitor.battery_monitor.psutil")
    def test_get_latest_snapshot(self, mock_psutil):
        mock_psutil.POWER_TIME_UNLIMITED = POWER_TIME_UNLIMITED
        mock_psutil.POWER_TIME_UNKNOWN = POWER_TIME_UNKNOWN
        mock_psutil.sensors_battery.return_value = FakeBattery(
            percent=60.0, secsleft=2000, power_plugged=False
        )

        mon = BatteryMonitor()
        assert mon.get_latest_snapshot() is None
        mon.take_snapshot()
        assert mon.get_latest_snapshot() is not None
        assert mon.get_latest_snapshot().percent == 60.0
