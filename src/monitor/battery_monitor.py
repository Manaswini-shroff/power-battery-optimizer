"""Real-time battery status monitoring.

Uses psutil.sensors_battery() to track battery percentage, charge/discharge
state, and calculates drain and charge rates over configurable intervals.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional

import psutil

logger = logging.getLogger(__name__)


@dataclass
class BatterySnapshot:
    """A single point-in-time battery measurement.

    Attributes:
        timestamp: When the snapshot was taken.
        percent: Battery charge percentage (0-100).
        is_charging: Whether the battery is currently charging.
        power_plugged: Whether AC power is connected.
        drain_rate: Estimated drain rate in percent per minute (negative = charging).
        estimated_minutes_remaining: Estimated minutes of battery life remaining.
    """

    timestamp: datetime
    percent: float
    is_charging: bool
    power_plugged: bool
    drain_rate: float = 0.0
    estimated_minutes_remaining: float = -1.0

    def to_dict(self) -> dict:
        """Serialize the snapshot to a dictionary."""
        return {
            "timestamp": self.timestamp.isoformat(),
            "percent": self.percent,
            "is_charging": self.is_charging,
            "power_plugged": self.power_plugged,
            "drain_rate": round(self.drain_rate, 4),
            "estimated_minutes_remaining": round(
                self.estimated_minutes_remaining, 1
            ),
        }


class BatteryMonitor:
    """Monitors battery status and calculates drain/charge rates.

    Collects periodic snapshots via psutil and derives rate-of-change
    metrics such as drain rate per minute, charge rate, and estimated
    remaining time.

    Args:
        interval_seconds: Seconds between consecutive readings.
    """

    def __init__(self, interval_seconds: int = 30) -> None:
        self.interval_seconds: int = interval_seconds
        self._snapshots: List[BatterySnapshot] = []
        self._charge_cycles: int = 0
        self._last_plugged_state: Optional[bool] = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def take_snapshot(self) -> Optional[BatterySnapshot]:
        """Take a single battery snapshot and store it.

        Returns:
            A BatterySnapshot if a battery is present, otherwise None.
        """
        battery = psutil.sensors_battery()
        if battery is None:
            logger.warning("No battery detected on this system.")
            return None

        now = datetime.now()
        drain_rate = self._calculate_drain_rate(battery.percent, now)
        est_remaining = self._estimate_remaining(battery, drain_rate)

        snapshot = BatterySnapshot(
            timestamp=now,
            percent=battery.percent,
            is_charging=battery.power_plugged and battery.percent < 100,
            power_plugged=battery.power_plugged,
            drain_rate=drain_rate,
            estimated_minutes_remaining=est_remaining,
        )

        self._track_charge_cycle(battery.power_plugged)
        self._snapshots.append(snapshot)

        logger.debug(
            "Snapshot: %.1f%% | plugged=%s | drain=%.3f%%/min",
            snapshot.percent,
            snapshot.power_plugged,
            snapshot.drain_rate,
        )
        return snapshot

    def get_snapshots(self) -> List[BatterySnapshot]:
        """Return all collected snapshots."""
        return list(self._snapshots)

    def get_latest_snapshot(self) -> Optional[BatterySnapshot]:
        """Return the most recent snapshot, or None if no data exists."""
        return self._snapshots[-1] if self._snapshots else None

    def get_charge_cycles(self) -> int:
        """Return the number of observed plug-to-unplug transitions."""
        return self._charge_cycles

    @property
    def average_drain_rate(self) -> float:
        """Average drain rate across all discharging snapshots (%%/min)."""
        discharging = [
            s.drain_rate for s in self._snapshots
            if not s.power_plugged and s.drain_rate > 0
        ]
        if not discharging:
            return 0.0
        return sum(discharging) / len(discharging)

    def monitor_continuous(
        self,
        duration_seconds: Optional[int] = None,
        callback=None,
    ) -> List[BatterySnapshot]:
        """Run continuous monitoring for the specified duration.

        Args:
            duration_seconds: Total monitoring time.  None = run until
                              interrupted.
            callback: Optional callable invoked with each new snapshot.

        Returns:
            All snapshots collected during this monitoring session.
        """
        start = time.time()
        session_snapshots: List[BatterySnapshot] = []

        try:
            while True:
                snapshot = self.take_snapshot()
                if snapshot:
                    session_snapshots.append(snapshot)
                    if callback:
                        callback(snapshot)

                if duration_seconds is not None:
                    elapsed = time.time() - start
                    if elapsed >= duration_seconds:
                        break

                time.sleep(self.interval_seconds)
        except KeyboardInterrupt:
            logger.info("Monitoring stopped by user.")

        return session_snapshots

    def clear_history(self) -> None:
        """Remove all recorded snapshots."""
        self._snapshots.clear()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _calculate_drain_rate(
        self, current_percent: float, now: datetime
    ) -> float:
        """Calculate drain rate in %/min compared to previous snapshot."""
        if not self._snapshots:
            return 0.0

        prev = self._snapshots[-1]
        elapsed_minutes = (now - prev.timestamp).total_seconds() / 60.0
        if elapsed_minutes <= 0:
            return 0.0

        delta = prev.percent - current_percent  # positive = draining
        return delta / elapsed_minutes

    def _estimate_remaining(
        self, battery, drain_rate: float
    ) -> float:
        """Estimate minutes remaining on battery.

        Uses the system-reported value when available; falls back to
        our calculated drain rate.
        """
        if battery.power_plugged:
            return -1.0  # Plugged in — not meaningful

        # psutil reports secsleft as psutil.POWER_TIME_UNLIMITED or seconds
        if (
            battery.secsleft is not None
            and battery.secsleft != psutil.POWER_TIME_UNLIMITED
            and battery.secsleft != psutil.POWER_TIME_UNKNOWN
            and battery.secsleft > 0
        ):
            return battery.secsleft / 60.0

        # Fallback: use our own drain rate
        if drain_rate > 0:
            return battery.percent / drain_rate
        return -1.0

    def _track_charge_cycle(self, currently_plugged: bool) -> None:
        """Detect plug-to-unplug transitions (charge cycles)."""
        if self._last_plugged_state is True and not currently_plugged:
            self._charge_cycles += 1
            logger.info(
                "Charge cycle detected (total: %d)", self._charge_cycles
            )
        self._last_plugged_state = currently_plugged
