"""Score system power efficiency on a 0-100 scale.

The composite score is built from five weighted components, each
scored individually with clear thresholds.  The result includes
per-component breakdowns and a human-readable status label.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

# Component weights (must sum to 1.0)
_WEIGHTS = {
    "drain_vs_workload": 0.40,
    "background_overhead": 0.20,
    "wake_source_frequency": 0.15,
    "cpu_freq_management": 0.15,
    "power_plan": 0.10,
}


def _status_label(score: float) -> str:
    """Map a 0-100 score to a human-readable status."""
    if score >= 85:
        return "Excellent"
    if score >= 70:
        return "Good"
    if score >= 50:
        return "Fair"
    return "Poor"


@dataclass
class EfficiencyReport:
    """Power efficiency analysis report.

    Attributes:
        overall_score: Composite efficiency score (0-100).
        component_scores: Per-component scores.
        status: Human-readable label (Excellent / Good / Fair / Poor).
        recommendations: List of short recommendation strings.
    """

    overall_score: float
    component_scores: Dict[str, float]
    status: str
    recommendations: List[str]

    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "overall_score": round(self.overall_score, 1),
            "component_scores": {
                k: round(v, 1) for k, v in self.component_scores.items()
            },
            "status": self.status,
            "recommendations": self.recommendations,
        }


class EfficiencyScorer:
    """Scores the system's power efficiency from 0 to 100.

    Each of the five components is scored individually using
    configurable thresholds, then combined via a weighted sum.

    Components and weights:
        * ``drain_vs_workload``  (40%) — drain rate relative to load
        * ``background_overhead`` (20%) — CPU consumed by background procs
        * ``wake_source_frequency`` (15%) — wake-ups per hour
        * ``cpu_freq_management``  (15%) — frequency vs. utilization
        * ``power_plan``           (10%) — plan appropriateness
    """

    # ------------------------------------------------------------------
    # Component scorers
    # ------------------------------------------------------------------

    @staticmethod
    def score_drain_vs_workload(
        drain_rate_per_hour: float,
        avg_cpu_percent: float,
    ) -> float:
        """Score drain rate relative to workload.

        Low drain at high CPU is excellent; high drain at low CPU is poor.

        Args:
            drain_rate_per_hour: Battery drain in %/hour.
            avg_cpu_percent: Average CPU utilization (0-100).

        Returns:
            Score from 0 to 100.
        """
        if drain_rate_per_hour <= 0:
            return 100.0

        # Expected drain rate for the workload level
        expected = 3.0 + (avg_cpu_percent / 100.0) * 17.0  # 3-20 range
        ratio = drain_rate_per_hour / expected if expected > 0 else 1.0

        if ratio <= 1.0:
            return 100.0
        if ratio >= 3.0:
            return 0.0
        # Linear interpolation between ratio 1.0 (100) and 3.0 (0)
        return max(0.0, 100.0 - (ratio - 1.0) * 50.0)

    @staticmethod
    def score_background_overhead(
        background_cpu_total: float,
    ) -> float:
        """Score the total CPU % consumed by background processes.

        Args:
            background_cpu_total: Sum of CPU% across background processes.

        Returns:
            Score from 0 to 100.
        """
        if background_cpu_total <= 2.0:
            return 100.0
        if background_cpu_total >= 40.0:
            return 0.0
        return max(0.0, 100.0 - (background_cpu_total - 2.0) * (100.0 / 38.0))

    @staticmethod
    def score_wake_frequency(wakes_per_hour: float) -> float:
        """Score wake-up frequency.

        Fewer wakes = better score.

        Args:
            wakes_per_hour: Average system wakes per hour.

        Returns:
            Score from 0 to 100.
        """
        if wakes_per_hour <= 1.0:
            return 100.0
        if wakes_per_hour >= 20.0:
            return 0.0
        return max(0.0, 100.0 - (wakes_per_hour - 1.0) * (100.0 / 19.0))

    @staticmethod
    def score_cpu_freq_management(
        current_freq_mhz: float,
        max_freq_mhz: float,
        cpu_utilization: float,
    ) -> float:
        """Score CPU frequency scaling relative to utilization.

        Running at maximum frequency during low utilization indicates
        poor frequency management.

        Args:
            current_freq_mhz: Current CPU frequency.
            max_freq_mhz: Maximum CPU frequency.
            cpu_utilization: CPU utilization percentage.

        Returns:
            Score from 0 to 100.
        """
        if max_freq_mhz <= 0:
            return 50.0  # Cannot evaluate

        freq_ratio = current_freq_mhz / max_freq_mhz
        util_ratio = cpu_utilization / 100.0

        # Ideal: freq_ratio tracks util_ratio.  Penalty for over-clocking
        # relative to utilization.
        if freq_ratio <= util_ratio + 0.2:
            return 100.0
        gap = freq_ratio - (util_ratio + 0.2)
        return max(0.0, 100.0 - gap * 125.0)

    @staticmethod
    def score_power_plan(
        plan_name: str,
        avg_cpu_percent: float,
    ) -> float:
        """Score whether the active power plan suits the workload.

        High Performance on a light workload is wasteful; Power Saver on
        a heavy workload may hurt responsiveness.

        Args:
            plan_name: Active power plan name.
            avg_cpu_percent: Average CPU utilization.

        Returns:
            Score from 0 to 100.
        """
        plan_lower = plan_name.lower()

        if "power saver" in plan_lower:
            # Good for idle/light, bad for heavy
            if avg_cpu_percent < 30:
                return 100.0
            if avg_cpu_percent > 70:
                return 40.0
            return 70.0

        if "high performance" in plan_lower:
            # Good for heavy, wasteful for idle/light
            if avg_cpu_percent > 70:
                return 100.0
            if avg_cpu_percent < 20:
                return 30.0
            return 60.0

        # "Balanced" or unknown — generally appropriate
        return 80.0

    # ------------------------------------------------------------------
    # Composite scoring
    # ------------------------------------------------------------------

    def score(
        self,
        drain_rate_per_hour: float = 0.0,
        avg_cpu_percent: float = 0.0,
        background_cpu_total: float = 0.0,
        wakes_per_hour: float = 0.0,
        current_freq_mhz: float = 0.0,
        max_freq_mhz: float = 0.0,
        cpu_utilization: float = 0.0,
        power_plan: str = "Balanced",
    ) -> EfficiencyReport:
        """Compute the composite efficiency score.

        All parameters correspond to the respective component scorers.

        Returns:
            An EfficiencyReport with per-component and overall scores.
        """
        components: Dict[str, float] = {
            "drain_vs_workload": self.score_drain_vs_workload(
                drain_rate_per_hour, avg_cpu_percent
            ),
            "background_overhead": self.score_background_overhead(
                background_cpu_total
            ),
            "wake_source_frequency": self.score_wake_frequency(
                wakes_per_hour
            ),
            "cpu_freq_management": self.score_cpu_freq_management(
                current_freq_mhz, max_freq_mhz, cpu_utilization
            ),
            "power_plan": self.score_power_plan(
                power_plan, avg_cpu_percent
            ),
        }

        overall = sum(
            components[k] * _WEIGHTS[k] for k in _WEIGHTS
        )

        recommendations = self._generate_recommendations(components)
        status = _status_label(overall)

        return EfficiencyReport(
            overall_score=overall,
            component_scores=components,
            status=status,
            recommendations=recommendations,
        )

    # ------------------------------------------------------------------
    # Recommendation hints (lightweight; full engine is in optimizer)
    # ------------------------------------------------------------------

    @staticmethod
    def _generate_recommendations(
        components: Dict[str, float],
    ) -> List[str]:
        """Generate brief recommendations for low-scoring components."""
        recs: List[str] = []
        if components.get("drain_vs_workload", 100) < 60:
            recs.append(
                "Battery drain is high relative to workload — "
                "investigate power-hungry processes."
            )
        if components.get("background_overhead", 100) < 60:
            recs.append(
                "Background processes are consuming significant CPU — "
                "review startup applications."
            )
        if components.get("wake_source_frequency", 100) < 60:
            recs.append(
                "Frequent wake events detected — "
                "disable unnecessary wake timers."
            )
        if components.get("cpu_freq_management", 100) < 60:
            recs.append(
                "CPU frequency is higher than utilization warrants — "
                "check power plan processor settings."
            )
        if components.get("power_plan", 100) < 60:
            recs.append(
                "Current power plan may not suit the workload — "
                "consider switching plans."
            )
        return recs
