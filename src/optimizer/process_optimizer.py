"""Identify power-hungry processes and suggest per-process optimizations.

Categorizes running processes, identifies those that could be deferred
or reduced in priority, and generates targeted suggestions while
respecting a system-critical allowlist.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import Enum
from typing import Dict, List

from src.monitor.process_power import (
    ProcessPowerInfo,
    ProcessPowerMonitor,
    SYSTEM_ALLOWLIST,
)

logger = logging.getLogger(__name__)


class ProcessCategory(str, Enum):
    """Classification of a process by type."""

    SYSTEM = "SYSTEM"
    USER_APP = "USER_APP"
    BACKGROUND_SERVICE = "BACKGROUND_SERVICE"
    BROWSER = "BROWSER"
    UNKNOWN = "UNKNOWN"


# Known browser process names (lowercase).
_BROWSER_NAMES = frozenset({
    "chrome.exe",
    "firefox.exe",
    "msedge.exe",
    "opera.exe",
    "brave.exe",
    "iexplore.exe",
    "vivaldi.exe",
})

# Well-known background services (lowercase, partial matches).
_BACKGROUND_KEYWORDS = (
    "update", "service", "agent", "helper", "daemon", "sync", "indexer",
)


@dataclass
class ProcessSuggestion:
    """Optimization suggestion for a specific process.

    Attributes:
        pid: Process identifier.
        name: Process name.
        category: Classified process type.
        cpu_percent: Current CPU usage.
        suggestion: Recommended action.
        reason: Why this process was flagged.
    """

    pid: int
    name: str
    category: ProcessCategory
    cpu_percent: float
    suggestion: str
    reason: str

    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "pid": self.pid,
            "name": self.name,
            "category": self.category.value,
            "cpu_percent": round(self.cpu_percent, 2),
            "suggestion": self.suggestion,
            "reason": self.reason,
        }


class ProcessOptimizer:
    """Analyzes running processes and generates power-saving suggestions.

    Respects a system-critical allowlist to avoid flagging essential
    Windows processes.  Categorizes each process and provides specific
    optimization advice.
    """

    def __init__(
        self,
        cpu_threshold: float = 3.0,
        additional_allowlist: frozenset = frozenset(),
    ) -> None:
        """
        Args:
            cpu_threshold: Minimum CPU% for a background process to be
                flagged.
            additional_allowlist: Extra process names (lowercase) to
                never flag.
        """
        self._cpu_threshold = cpu_threshold
        self._allowlist = SYSTEM_ALLOWLIST | additional_allowlist

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def analyze_processes(
        self, processes: List[ProcessPowerInfo]
    ) -> List[ProcessSuggestion]:
        """Generate optimization suggestions for the provided processes.

        Args:
            processes: List from :class:`ProcessPowerMonitor`.

        Returns:
            Suggestions for processes that could benefit from optimization.
        """
        suggestions: List[ProcessSuggestion] = []
        for proc in processes:
            if self._is_allowlisted(proc.name):
                continue
            if not proc.is_background:
                continue
            if proc.cpu_percent < self._cpu_threshold:
                continue

            category = self.categorize(proc.name)
            suggestion, reason = self._build_suggestion(proc, category)
            suggestions.append(
                ProcessSuggestion(
                    pid=proc.pid,
                    name=proc.name,
                    category=category,
                    cpu_percent=proc.cpu_percent,
                    suggestion=suggestion,
                    reason=reason,
                )
            )
        # Sort by CPU impact descending.
        suggestions.sort(key=lambda s: s.cpu_percent, reverse=True)
        return suggestions

    @staticmethod
    def categorize(name: str) -> ProcessCategory:
        """Classify a process name into a ProcessCategory."""
        lower = name.lower()
        if lower in SYSTEM_ALLOWLIST:
            return ProcessCategory.SYSTEM
        if lower in _BROWSER_NAMES:
            return ProcessCategory.BROWSER
        if any(kw in lower for kw in _BACKGROUND_KEYWORDS):
            return ProcessCategory.BACKGROUND_SERVICE
        # Heuristic: if name ends with .exe and not matched above,
        # treat as a user app.
        if lower.endswith(".exe"):
            return ProcessCategory.USER_APP
        return ProcessCategory.UNKNOWN

    def get_power_hogs(
        self, processes: List[ProcessPowerInfo], top_n: int = 5
    ) -> List[ProcessPowerInfo]:
        """Return the top-N non-allowlisted power-hungry processes."""
        filtered = [
            p for p in processes if not self._is_allowlisted(p.name)
        ]
        filtered.sort(key=lambda p: p.power_impact_score, reverse=True)
        return filtered[:top_n]

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _is_allowlisted(self, name: str) -> bool:
        """Check if the process is on the system-critical allowlist."""
        return name.lower() in self._allowlist

    @staticmethod
    def _build_suggestion(
        proc: ProcessPowerInfo,
        category: ProcessCategory,
    ) -> tuple:
        """Return (suggestion, reason) strings for a flagged process."""
        if category == ProcessCategory.BROWSER:
            return (
                f"Reduce open tabs in {proc.name} or close background tabs.",
                f"{proc.name} is using {proc.cpu_percent:.1f}% CPU — "
                f"browsers are a major power consumer.",
            )
        if category == ProcessCategory.BACKGROUND_SERVICE:
            return (
                f"Defer or disable {proc.name} while on battery.",
                f"{proc.name} is running as a background service using "
                f"{proc.cpu_percent:.1f}% CPU.",
            )
        # Generic suggestion
        return (
            f"Consider closing {proc.name} or lowering its priority.",
            f"{proc.name} is using {proc.cpu_percent:.1f}% CPU in the "
            f"background.",
        )
