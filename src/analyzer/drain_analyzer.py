"""Analyze battery drain patterns and rates.

Accepts a sequence of :class:`BatterySnapshot` objects and derives
aggregate statistics, hourly breakdowns, anomaly detection, and
comparison between baseline and current drain behavior.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from src.monitor.battery_monitor import BatterySnapshot

logger = logging.getLogger(__name__)

# A sudden drop exceeding this percentage within ANOMALY_WINDOW_MINUTES
# is flagged as anomalous.
ANOMALY_THRESHOLD_PERCENT = 5.0
ANOMALY_WINDOW_MINUTES = 5.0


@dataclass
class DrainReport:
    """Aggregated drain analysis results.

    Attributes:
        average_drain_rate: Average drain in % per hour.
        peak_drain_rate: Highest observed drain in % per hour.
        peak_drain_time: Timestamp when peak drain occurred.
        estimated_battery_life_hours: Projected battery life at current rate.
        drain_by_hour: Mapping of hour label to drain rate (% / hour).
        anomalies: List of (timestamp, drop_percent) tuples for anomalous
            drain periods.
        total_snapshots: Number of snapshots analyzed.
        analysis_duration_minutes: Time span covered by the data.
    """

    average_drain_rate: float
    peak_drain_rate: float
    peak_drain_time: Optional[datetime]
    estimated_battery_life_hours: float
    drain_by_hour: Dict[str, float]
    anomalies: List[Tuple[datetime, float]]
    total_snapshots: int
    analysis_duration_minutes: float

    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "average_drain_rate": round(self.average_drain_rate, 2),
            "peak_drain_rate": round(self.peak_drain_rate, 2),
            "peak_drain_time": (
                self.peak_drain_time.isoformat()
                if self.peak_drain_time
                else None
            ),
            "estimated_battery_life_hours": round(
                self.estimated_battery_life_hours, 1
            ),
            "drain_by_hour": {
                k: round(v, 2) for k, v in self.drain_by_hour.items()
            },
            "anomalies": [
                {"time": t.isoformat(), "drop_percent": round(d, 2)}
                for t, d in self.anomalies
            ],
            "total_snapshots": self.total_snapshots,
            "analysis_duration_minutes": round(
                self.analysis_duration_minutes, 1
            ),
        }


class DrainAnalyzer:
    """Analyzes battery drain from a series of snapshots.

    Provides average/peak drain rates, hourly breakdown, anomaly
    detection, and comparison between baseline and current data.
    """

    def analyze(self, snapshots: List[BatterySnapshot]) -> DrainReport:
        """Run a full drain analysis on the provided snapshots.

        Args:
            snapshots: Chronologically ordered battery snapshots.

        Returns:
            A DrainReport summarizing the analysis.
        """
        if not snapshots:
            return self._empty_report()

        # Only consider discharging snapshots for drain analysis
        discharging = [s for s in snapshots if not s.power_plugged]
        if not discharging:
            return self._empty_report()

        drain_rates = self._compute_drain_rates(discharging)
        avg_rate = sum(drain_rates) / len(drain_rates) if drain_rates else 0.0
        avg_rate_per_hour = avg_rate * 60.0

        peak_rate, peak_time = self._find_peak(discharging, drain_rates)
        peak_rate_per_hour = peak_rate * 60.0

        latest = discharging[-1]
        est_life = (
            latest.percent / avg_rate_per_hour if avg_rate_per_hour > 0 else -1.0
        )

        drain_by_hour = self._hourly_breakdown(discharging)
        anomalies = self._detect_anomalies(discharging)

        duration = (
            (discharging[-1].timestamp - discharging[0].timestamp).total_seconds()
            / 60.0
        )

        return DrainReport(
            average_drain_rate=avg_rate_per_hour,
            peak_drain_rate=peak_rate_per_hour,
            peak_drain_time=peak_time,
            estimated_battery_life_hours=est_life,
            drain_by_hour=drain_by_hour,
            anomalies=anomalies,
            total_snapshots=len(discharging),
            analysis_duration_minutes=duration,
        )

    def drain_comparison(
        self,
        baseline: List[BatterySnapshot],
        current: List[BatterySnapshot],
    ) -> Dict[str, float]:
        """Compare drain rates between a baseline and current dataset.

        Returns:
            Dictionary with baseline_rate, current_rate, and
            improvement_percent (positive = better).
        """
        base_report = self.analyze(baseline)
        curr_report = self.analyze(current)

        base_rate = base_report.average_drain_rate
        curr_rate = curr_report.average_drain_rate

        improvement = 0.0
        if base_rate > 0:
            improvement = ((base_rate - curr_rate) / base_rate) * 100.0

        return {
            "baseline_rate": round(base_rate, 2),
            "current_rate": round(curr_rate, 2),
            "improvement_percent": round(improvement, 2),
        }

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _compute_drain_rates(
        snapshots: List[BatterySnapshot],
    ) -> List[float]:
        """Compute per-interval drain rates in %/min."""
        rates: List[float] = []
        for i in range(1, len(snapshots)):
            prev, curr = snapshots[i - 1], snapshots[i]
            dt_min = (
                (curr.timestamp - prev.timestamp).total_seconds() / 60.0
            )
            if dt_min <= 0:
                continue
            drop = prev.percent - curr.percent
            rates.append(drop / dt_min)
        return rates

    @staticmethod
    def _find_peak(
        snapshots: List[BatterySnapshot],
        rates: List[float],
    ) -> Tuple[float, Optional[datetime]]:
        """Find the peak drain rate and when it occurred."""
        if not rates:
            return 0.0, None
        max_idx = max(range(len(rates)), key=lambda i: rates[i])
        # The rate at index i corresponds to the interval ending at
        # snapshots[i + 1].
        return rates[max_idx], snapshots[max_idx + 1].timestamp

    @staticmethod
    def _hourly_breakdown(
        snapshots: List[BatterySnapshot],
    ) -> Dict[str, float]:
        """Group snapshots by clock hour and compute avg drain %/hr."""
        by_hour: Dict[str, List[float]] = defaultdict(list)

        for i in range(1, len(snapshots)):
            prev, curr = snapshots[i - 1], snapshots[i]
            dt_min = (
                (curr.timestamp - prev.timestamp).total_seconds() / 60.0
            )
            if dt_min <= 0:
                continue
            rate_per_hour = ((prev.percent - curr.percent) / dt_min) * 60.0
            hour_label = curr.timestamp.strftime("%H:00")
            by_hour[hour_label].append(rate_per_hour)

        return {
            hour: sum(vals) / len(vals)
            for hour, vals in sorted(by_hour.items())
        }

    @staticmethod
    def _detect_anomalies(
        snapshots: List[BatterySnapshot],
    ) -> List[Tuple[datetime, float]]:
        """Detect sudden drain drops exceeding the anomaly threshold."""
        anomalies: List[Tuple[datetime, float]] = []
        for i in range(1, len(snapshots)):
            prev, curr = snapshots[i - 1], snapshots[i]
            dt_min = (
                (curr.timestamp - prev.timestamp).total_seconds() / 60.0
            )
            if dt_min <= 0 or dt_min > ANOMALY_WINDOW_MINUTES:
                continue
            drop = prev.percent - curr.percent
            if drop >= ANOMALY_THRESHOLD_PERCENT:
                anomalies.append((curr.timestamp, drop))
                logger.warning(
                    "Anomalous drain: %.1f%% drop in %.1f min at %s",
                    drop,
                    dt_min,
                    curr.timestamp,
                )
        return anomalies

    @staticmethod
    def _empty_report() -> DrainReport:
        """Return a report with no data."""
        return DrainReport(
            average_drain_rate=0.0,
            peak_drain_rate=0.0,
            peak_drain_time=None,
            estimated_battery_life_hours=-1.0,
            drain_by_hour={},
            anomalies=[],
            total_snapshots=0,
            analysis_duration_minutes=0.0,
        )
