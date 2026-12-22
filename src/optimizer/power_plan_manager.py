"""Windows power plan analysis and switching.

Wraps ``powercfg`` to list, inspect, compare, and recommend Windows
power plans based on current workload and battery state.
"""

from __future__ import annotations

import logging
import re
import subprocess
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from src.monitor.power_state_monitor import PowerPlanInfo, PowerStateMonitor

logger = logging.getLogger(__name__)


@dataclass
class PlanComparison:
    """Side-by-side comparison of two power plans.

    Attributes:
        plan_a: Name of the first plan.
        plan_b: Name of the second plan.
        differences: Mapping of setting name to (plan_a_value, plan_b_value).
    """

    plan_a: str
    plan_b: str
    differences: Dict[str, tuple]

    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "plan_a": self.plan_a,
            "plan_b": self.plan_b,
            "differences": {
                k: {"plan_a": v[0], "plan_b": v[1]}
                for k, v in self.differences.items()
            },
        }


@dataclass
class PlanRecommendation:
    """A recommended power plan based on current conditions.

    Attributes:
        recommended_plan: Name of the recommended plan.
        reason: Why this plan was chosen.
        current_plan: Name of the currently active plan.
        should_switch: Whether a switch is advisable.
    """

    recommended_plan: str
    reason: str
    current_plan: str
    should_switch: bool

    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "recommended_plan": self.recommended_plan,
            "reason": self.reason,
            "current_plan": self.current_plan,
            "should_switch": self.should_switch,
        }


class PowerPlanManager:
    """Manages Windows power plans — list, analyze, compare, recommend.

    Relies on :class:`PowerStateMonitor` for low-level ``powercfg``
    access and adds higher-level analysis on top.
    """

    def __init__(self) -> None:
        self._monitor = PowerStateMonitor()

    # ------------------------------------------------------------------
    # Plan listing
    # ------------------------------------------------------------------

    def list_plans(self) -> List[PowerPlanInfo]:
        """Return all available power plans."""
        return self._monitor.list_power_plans()

    def get_active_plan(self) -> str:
        """Return the name of the active power plan."""
        return self._monitor.get_active_plan()

    def get_plan_details(self, plan_guid: Optional[str] = None) -> str:
        """Return verbose settings for a plan (defaults to active)."""
        return self._monitor.get_plan_details(plan_guid)

    # ------------------------------------------------------------------
    # Plan analysis
    # ------------------------------------------------------------------

    def analyze_plan(self, plan_name: Optional[str] = None) -> Dict[str, str]:
        """Return a high-level analysis of the given (or active) plan.

        The analysis includes a suitability note for common workloads.
        """
        name = plan_name or self.get_active_plan()
        lower = name.lower()

        analysis: Dict[str, str] = {"plan_name": name}

        if "high performance" in lower:
            analysis["profile"] = "Maximum Performance"
            analysis["cpu_policy"] = "Always run at maximum frequency"
            analysis["sleep_policy"] = "Aggressive wakefulness — fewer sleep transitions"
            analysis["best_for"] = "CPU-intensive workloads, gaming, compilation"
            analysis["battery_impact"] = "High drain — not recommended on battery"
        elif "power saver" in lower:
            analysis["profile"] = "Power Saver"
            analysis["cpu_policy"] = "Minimum frequency unless load demands more"
            analysis["sleep_policy"] = "Aggressive sleep — quick display off and sleep"
            analysis["best_for"] = "Extending battery life during light tasks"
            analysis["battery_impact"] = "Lowest drain — ideal for travel"
        else:
            analysis["profile"] = "Balanced"
            analysis["cpu_policy"] = "Dynamic frequency scaling with load"
            analysis["sleep_policy"] = "Moderate sleep timers"
            analysis["best_for"] = "General-purpose usage"
            analysis["battery_impact"] = "Moderate drain — good all-around"

        return analysis

    # ------------------------------------------------------------------
    # Plan comparison
    # ------------------------------------------------------------------

    def compare_plans(
        self, plan_a_name: str, plan_b_name: str
    ) -> PlanComparison:
        """Compare two plans by their high-level settings.

        Returns:
            A PlanComparison with notable differences.
        """
        a = self.analyze_plan(plan_a_name)
        b = self.analyze_plan(plan_b_name)

        diffs: Dict[str, tuple] = {}
        all_keys = set(a.keys()) | set(b.keys())
        for key in sorted(all_keys):
            val_a = a.get(key, "N/A")
            val_b = b.get(key, "N/A")
            if val_a != val_b:
                diffs[key] = (val_a, val_b)

        return PlanComparison(
            plan_a=plan_a_name,
            plan_b=plan_b_name,
            differences=diffs,
        )

    # ------------------------------------------------------------------
    # Plan recommendation
    # ------------------------------------------------------------------

    def recommend_plan(
        self,
        battery_percent: float,
        workload_intensity: str,
        user_preference: Optional[str] = None,
    ) -> PlanRecommendation:
        """Recommend the best power plan for the current conditions.

        Args:
            battery_percent: Current battery level (0-100).
            workload_intensity: ``"idle"`` / ``"light"`` / ``"heavy"``.
            user_preference: Optional user-requested plan name.

        Returns:
            A PlanRecommendation with the suggested plan.
        """
        current = self.get_active_plan()

        # If user has an explicit preference, respect it.
        if user_preference:
            return PlanRecommendation(
                recommended_plan=user_preference,
                reason="User preference override.",
                current_plan=current,
                should_switch=(
                    user_preference.lower() not in current.lower()
                ),
            )

        # Decision matrix:
        # Low battery (<20%) -> Power Saver regardless
        if battery_percent < 20:
            rec = "Power saver"
            reason = "Battery is critically low — switching to Power Saver."
        elif battery_percent < 40 and workload_intensity in ("idle", "light"):
            rec = "Power saver"
            reason = (
                "Battery is below 40% and workload is light — "
                "Power Saver will maximize remaining time."
            )
        elif workload_intensity == "heavy":
            rec = "Balanced"
            reason = (
                "Workload is heavy — Balanced provides good performance "
                "without excessive drain."
            )
        else:
            rec = "Balanced"
            reason = (
                "Balanced plan is appropriate for current conditions."
            )

        should_switch = rec.lower() not in current.lower()
        return PlanRecommendation(
            recommended_plan=rec,
            reason=reason,
            current_plan=current,
            should_switch=should_switch,
        )

    # ------------------------------------------------------------------
    # Plan switching (read-only analysis tool — actual switching
    # requires admin privileges, so we just provide the command)
    # ------------------------------------------------------------------

    @staticmethod
    def get_switch_command(plan_guid: str) -> str:
        """Return the ``powercfg`` command to activate a given plan.

        The caller is responsible for executing this with appropriate
        privileges.
        """
        return f"powercfg /setactive {plan_guid}"
