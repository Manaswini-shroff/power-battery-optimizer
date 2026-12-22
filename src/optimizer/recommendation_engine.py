"""Generate actionable optimization recommendations.

Takes an :class:`EfficiencyReport` together with contextual data (top
processes, wake events, power plan) and produces a prioritized list of
specific actions the user can take to improve battery life.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, Optional

from src.analyzer.efficiency_scorer import EfficiencyReport
from src.monitor.process_power import ProcessPowerInfo
from src.monitor.wake_source_tracker import WakeEvent

logger = logging.getLogger(__name__)


class RecommendationCategory(str, Enum):
    """High-level category of an optimization recommendation."""

    PROCESS = "PROCESS"
    POWER_PLAN = "POWER_PLAN"
    WAKE_TIMER = "WAKE_TIMER"
    DISPLAY = "DISPLAY"
    GENERAL = "GENERAL"


class Severity(str, Enum):
    """Impact severity of a recommendation."""

    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


@dataclass
class Recommendation:
    """A single optimization recommendation.

    Attributes:
        category: Classification of the recommendation.
        severity: Expected impact level.
        description: Human-readable explanation.
        estimated_impact_minutes: Estimated battery-life improvement in
            minutes if applied.
        action: Short imperative action string (e.g. "Close OneDrive.exe").
    """

    category: RecommendationCategory
    severity: Severity
    description: str
    estimated_impact_minutes: float
    action: str

    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "category": self.category.value,
            "severity": self.severity.value,
            "description": self.description,
            "estimated_impact_minutes": round(
                self.estimated_impact_minutes, 1
            ),
            "action": self.action,
        }


class RecommendationEngine:
    """Generates optimization recommendations from analysis results.

    Consumes an efficiency report plus optional contextual data
    (process list, wake events, active power plan, workload class)
    to produce specific, actionable suggestions sorted by severity.
    """

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def generate(
        self,
        report: EfficiencyReport,
        top_processes: Optional[List[ProcessPowerInfo]] = None,
        wake_events: Optional[List[WakeEvent]] = None,
        active_plan: str = "Balanced",
        workload_class: str = "light",
        battery_percent: float = 100.0,
    ) -> List[Recommendation]:
        """Generate a full set of recommendations.

        Args:
            report: The efficiency report to base recommendations on.
            top_processes: Highest-impact processes from ProcessPowerMonitor.
            wake_events: Recent wake events from WakeSourceTracker.
            active_plan: Name of the active Windows power plan.
            workload_class: Current workload classification
                (``"idle"`` / ``"light"`` / ``"heavy"``).
            battery_percent: Current battery percentage.

        Returns:
            List of Recommendation objects sorted by severity
            (HIGH first).
        """
        recs: List[Recommendation] = []

        recs.extend(
            self._process_recommendations(top_processes or [])
        )
        recs.extend(
            self._power_plan_recommendations(active_plan, workload_class)
        )
        recs.extend(
            self._wake_timer_recommendations(wake_events or [])
        )
        recs.extend(self._display_recommendations(battery_percent))
        recs.extend(
            self._general_recommendations(report, battery_percent)
        )

        # Sort: HIGH > MEDIUM > LOW
        severity_order = {Severity.HIGH: 0, Severity.MEDIUM: 1, Severity.LOW: 2}
        recs.sort(key=lambda r: severity_order.get(r.severity, 3))
        return recs

    # ------------------------------------------------------------------
    # Category generators
    # ------------------------------------------------------------------

    @staticmethod
    def _process_recommendations(
        processes: List[ProcessPowerInfo],
    ) -> List[Recommendation]:
        """Recommend actions for high-impact background processes."""
        recs: List[Recommendation] = []
        for proc in processes:
            if not proc.is_background:
                continue
            if proc.power_impact_score < 5.0:
                continue

            severity = Severity.HIGH if proc.cpu_percent > 10 else Severity.MEDIUM
            impact = proc.cpu_percent * 3.0  # rough minute estimate

            recs.append(
                Recommendation(
                    category=RecommendationCategory.PROCESS,
                    severity=severity,
                    description=(
                        f'"{proc.name}" (PID {proc.pid}) is using '
                        f"{proc.cpu_percent:.1f}% CPU in the background — "
                        f"consider closing or disabling at startup."
                    ),
                    estimated_impact_minutes=impact,
                    action=f"Close or disable {proc.name}",
                )
            )
        return recs

    @staticmethod
    def _power_plan_recommendations(
        plan: str,
        workload: str,
    ) -> List[Recommendation]:
        """Recommend a power plan switch if the current plan is suboptimal."""
        recs: List[Recommendation] = []
        plan_lower = plan.lower()

        if "high performance" in plan_lower and workload in ("idle", "light"):
            recs.append(
                Recommendation(
                    category=RecommendationCategory.POWER_PLAN,
                    severity=Severity.MEDIUM,
                    description=(
                        f'Current plan is "{plan}" but workload is '
                        f"{workload} — switch to Balanced or Power Saver."
                    ),
                    estimated_impact_minutes=30.0,
                    action="Switch power plan to Balanced",
                )
            )

        if "power saver" in plan_lower and workload == "heavy":
            recs.append(
                Recommendation(
                    category=RecommendationCategory.POWER_PLAN,
                    severity=Severity.LOW,
                    description=(
                        f'Current plan is "{plan}" but workload is heavy — '
                        f"consider Balanced for better responsiveness."
                    ),
                    estimated_impact_minutes=0.0,
                    action="Switch power plan to Balanced",
                )
            )
        return recs

    @staticmethod
    def _wake_timer_recommendations(
        events: List[WakeEvent],
    ) -> List[Recommendation]:
        """Recommend disabling frequent wake timers."""
        recs: List[Recommendation] = []
        # Group events by source
        source_counts: Dict[str, int] = {}
        for event in events:
            source_counts[event.source] = source_counts.get(event.source, 0) + 1

        for source, count in source_counts.items():
            if count >= 2:
                recs.append(
                    Recommendation(
                        category=RecommendationCategory.WAKE_TIMER,
                        severity=Severity.MEDIUM,
                        description=(
                            f'Wake timer from "{source}" triggered {count} '
                            f"times — consider disabling."
                        ),
                        estimated_impact_minutes=count * 5.0,
                        action=f"Disable wake timer for {source}",
                    )
                )
        return recs

    @staticmethod
    def _display_recommendations(
        battery_percent: float,
    ) -> List[Recommendation]:
        """Suggest display adjustments when battery is low."""
        recs: List[Recommendation] = []
        if battery_percent < 40.0:
            recs.append(
                Recommendation(
                    category=RecommendationCategory.DISPLAY,
                    severity=Severity.LOW,
                    description=(
                        "Battery is below 40% — reducing screen brightness "
                        "can extend battery life."
                    ),
                    estimated_impact_minutes=20.0,
                    action="Reduce screen brightness to 40-50%",
                )
            )
        return recs

    @staticmethod
    def _general_recommendations(
        report: EfficiencyReport,
        battery_percent: float,
    ) -> List[Recommendation]:
        """Generate catch-all general recommendations."""
        recs: List[Recommendation] = []

        if report.overall_score < 50:
            recs.append(
                Recommendation(
                    category=RecommendationCategory.GENERAL,
                    severity=Severity.HIGH,
                    description=(
                        "Overall efficiency is Poor — review all "
                        "component scores for targeted fixes."
                    ),
                    estimated_impact_minutes=60.0,
                    action="Run full optimization review",
                )
            )

        recs.append(
            Recommendation(
                category=RecommendationCategory.GENERAL,
                severity=Severity.LOW,
                description=(
                    "Disable Bluetooth and Wi-Fi when not in use to "
                    "conserve battery."
                ),
                estimated_impact_minutes=10.0,
                action="Disable unused wireless adapters",
            )
        )
        return recs
