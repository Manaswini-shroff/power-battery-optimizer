"""Track CPU power states, frequency scaling, and active Windows power plans.

Wraps ``powercfg`` commands and psutil CPU frequency/utilization data to
estimate the system's current power-state behavior.
"""

from __future__ import annotations

import logging
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional

import psutil

logger = logging.getLogger(__name__)

# CPU utilization thresholds used to estimate power-state behavior.
_IDLE_THRESHOLD = 5.0
_LIGHT_THRESHOLD = 30.0
_ACTIVE_THRESHOLD = 70.0


@dataclass
class PowerState:
    """Snapshot of the system's power state.

    Attributes:
        timestamp: When the reading was taken.
        active_plan: Name of the active Windows power plan.
        cpu_freq_current: Current CPU frequency in MHz.
        cpu_freq_max: Maximum CPU frequency in MHz.
        cpu_utilization: CPU utilization percentage (0-100).
        estimated_power_state: Human-readable estimated power state label.
    """

    timestamp: datetime
    active_plan: str
    cpu_freq_current: float
    cpu_freq_max: float
    cpu_utilization: float
    estimated_power_state: str

    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "timestamp": self.timestamp.isoformat(),
            "active_plan": self.active_plan,
            "cpu_freq_current": round(self.cpu_freq_current, 1),
            "cpu_freq_max": round(self.cpu_freq_max, 1),
            "cpu_utilization": round(self.cpu_utilization, 1),
            "estimated_power_state": self.estimated_power_state,
        }


@dataclass
class PowerPlanInfo:
    """Describes a Windows power plan.

    Attributes:
        guid: The plan's GUID string.
        name: Human-readable plan name.
        is_active: Whether this plan is currently active.
    """

    guid: str
    name: str
    is_active: bool


class PowerStateMonitor:
    """Reads Windows power plan configuration and CPU frequency data.

    Provides a combined view of the software-controlled power plan and
    the hardware-level CPU frequency / utilization.
    """

    # ------------------------------------------------------------------
    # Power-plan helpers (via powercfg)
    # ------------------------------------------------------------------

    @staticmethod
    def get_active_plan() -> str:
        """Return the name of the currently active Windows power plan.

        Falls back to ``"Unknown"`` if the command fails.
        """
        try:
            result = subprocess.run(
                ["powercfg", "/getactivescheme"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode == 0:
                match = re.search(r"\((.+)\)", result.stdout)
                if match:
                    return match.group(1).strip()
        except (subprocess.SubprocessError, OSError) as exc:
            logger.warning("Failed to query active power plan: %s", exc)
        return "Unknown"

    @staticmethod
    def list_power_plans() -> List[PowerPlanInfo]:
        """List all available Windows power plans.

        Returns:
            List of PowerPlanInfo objects.
        """
        plans: List[PowerPlanInfo] = []
        try:
            result = subprocess.run(
                ["powercfg", "/list"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode == 0:
                for line in result.stdout.splitlines():
                    match = re.search(
                        r"GUID:\s*(\S+)\s+\((.+?)\)(\s+\*)?", line
                    )
                    if match:
                        plans.append(
                            PowerPlanInfo(
                                guid=match.group(1),
                                name=match.group(2).strip(),
                                is_active=match.group(3) is not None,
                            )
                        )
        except (subprocess.SubprocessError, OSError) as exc:
            logger.warning("Failed to list power plans: %s", exc)
        return plans

    # ------------------------------------------------------------------
    # CPU frequency / utilization
    # ------------------------------------------------------------------

    @staticmethod
    def get_cpu_frequency() -> Dict[str, float]:
        """Return current, min, and max CPU frequencies in MHz."""
        freq = psutil.cpu_freq()
        if freq is None:
            return {"current": 0.0, "min": 0.0, "max": 0.0}
        return {
            "current": freq.current,
            "min": freq.min,
            "max": freq.max,
        }

    @staticmethod
    def get_cpu_utilization(interval: float = 1.0) -> float:
        """Return overall CPU utilization percentage."""
        return psutil.cpu_percent(interval=interval)

    @staticmethod
    def classify_power_state(cpu_utilization: float) -> str:
        """Classify the estimated power state based on CPU utilization.

        Mapping (approximates C-state behavior):
            * < 5%   -> Idle   (deep C-states likely)
            * 5-30%  -> Light  (moderate power draw)
            * 30-70% -> Active (performance mode)
            * > 70%  -> Heavy  (maximum performance, highest power)
        """
        if cpu_utilization < _IDLE_THRESHOLD:
            return "Idle"
        if cpu_utilization < _LIGHT_THRESHOLD:
            return "Light"
        if cpu_utilization < _ACTIVE_THRESHOLD:
            return "Active"
        return "Heavy"

    # ------------------------------------------------------------------
    # Combined snapshot
    # ------------------------------------------------------------------

    def take_snapshot(self, cpu_interval: float = 1.0) -> PowerState:
        """Capture a full power-state snapshot.

        Args:
            cpu_interval: Seconds over which to measure CPU utilization.

        Returns:
            A PowerState dataclass instance.
        """
        active_plan = self.get_active_plan()
        freq = self.get_cpu_frequency()
        utilization = self.get_cpu_utilization(interval=cpu_interval)
        state_label = self.classify_power_state(utilization)

        return PowerState(
            timestamp=datetime.now(),
            active_plan=active_plan,
            cpu_freq_current=freq["current"],
            cpu_freq_max=freq["max"],
            cpu_utilization=utilization,
            estimated_power_state=state_label,
        )

    def get_plan_details(self, plan_guid: Optional[str] = None) -> str:
        """Return verbose power plan settings as a string.

        Args:
            plan_guid: GUID of the plan to query. ``None`` uses the
                       active plan.

        Returns:
            Raw ``powercfg /query`` output or an error message.
        """
        cmd = ["powercfg", "/query"]
        if plan_guid:
            cmd.append(plan_guid)
        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=15
            )
            if result.returncode == 0:
                return result.stdout
        except (subprocess.SubprocessError, OSError) as exc:
            logger.warning("Failed to query plan details: %s", exc)
        return "Unable to retrieve plan details."
