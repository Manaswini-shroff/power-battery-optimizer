"""Track what causes system and device wake-ups.

Parses ``powercfg /waketimers`` and ``powercfg /lastwake`` output to
identify, categorize, and log wake sources.
"""

from __future__ import annotations

import logging
import re
import subprocess
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import List, Optional

logger = logging.getLogger(__name__)


class WakeCategory(str, Enum):
    """Classification of a wake-up source."""

    TIMER = "TIMER"
    DEVICE = "DEVICE"
    NETWORK = "NETWORK"
    USER = "USER"
    UNKNOWN = "UNKNOWN"


@dataclass
class WakeEvent:
    """Represents a single wake-up event.

    Attributes:
        timestamp: When the event was recorded (or discovered).
        source: Raw source string from powercfg output.
        category: Classified wake category.
        description: Human-readable description of the wake reason.
    """

    timestamp: datetime
    source: str
    category: WakeCategory
    description: str

    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "timestamp": self.timestamp.isoformat(),
            "source": self.source,
            "category": self.category.value,
            "description": self.description,
        }


class WakeSourceTracker:
    """Discovers and categorizes system wake sources on Windows.

    Uses ``powercfg`` CLI to list active wake timers and retrieve
    information about the most recent wake event.
    """

    def __init__(self) -> None:
        self._events: List[WakeEvent] = []

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get_wake_timers(self) -> List[WakeEvent]:
        """Query active wake timers via ``powercfg /waketimers``.

        Returns:
            List of WakeEvent objects for each active timer.
        """
        events: List[WakeEvent] = []
        try:
            result = subprocess.run(
                ["powercfg", "/waketimers"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode == 0:
                events = self._parse_wake_timers(result.stdout)
        except (subprocess.SubprocessError, OSError) as exc:
            logger.warning("Failed to query wake timers: %s", exc)
        self._events.extend(events)
        return events

    def get_last_wake(self) -> Optional[WakeEvent]:
        """Retrieve the last wake source via ``powercfg /lastwake``.

        Returns:
            A WakeEvent for the last wake, or None on failure.
        """
        try:
            result = subprocess.run(
                ["powercfg", "/lastwake"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode == 0:
                event = self._parse_last_wake(result.stdout)
                if event:
                    self._events.append(event)
                    return event
        except (subprocess.SubprocessError, OSError) as exc:
            logger.warning("Failed to query last wake source: %s", exc)
        return None

    def get_all_events(self) -> List[WakeEvent]:
        """Return all wake events collected so far."""
        return list(self._events)

    def get_wake_frequency(self) -> float:
        """Calculate average wake events per hour based on collected data.

        Returns:
            Average wakes per hour, or 0.0 if insufficient data.
        """
        if len(self._events) < 2:
            return 0.0
        timestamps = sorted(e.timestamp for e in self._events)
        span_hours = (
            (timestamps[-1] - timestamps[0]).total_seconds() / 3600.0
        )
        if span_hours <= 0:
            return 0.0
        return len(self._events) / span_hours

    def categorize_source(self, source: str) -> WakeCategory:
        """Classify a raw wake-source string into a WakeCategory."""
        lower = source.lower()
        if any(kw in lower for kw in ("timer", "scheduled", "rtc")):
            return WakeCategory.TIMER
        if any(kw in lower for kw in ("device", "usb", "hid", "keyboard", "mouse")):
            return WakeCategory.DEVICE
        if any(kw in lower for kw in ("network", "lan", "wi-fi", "wifi", "ethernet")):
            return WakeCategory.NETWORK
        if any(kw in lower for kw in ("power button", "lid", "user")):
            return WakeCategory.USER
        return WakeCategory.UNKNOWN

    # ------------------------------------------------------------------
    # Parsers
    # ------------------------------------------------------------------

    def _parse_wake_timers(self, output: str) -> List[WakeEvent]:
        """Parse the output of ``powercfg /waketimers``."""
        events: List[WakeEvent] = []
        now = datetime.now()

        # Each timer entry typically looks like:
        #   Timer set by [Process] expires at <time> ...
        for line in output.splitlines():
            line = line.strip()
            if not line or line.lower().startswith("there are no"):
                continue

            # Attempt to extract the process/owner
            match = re.search(
                r"(?:set by|owned by)\s+\[?(.+?)\]?(?:\s+expires|\s*$)",
                line,
                re.IGNORECASE,
            )
            source = match.group(1).strip() if match else line
            category = self.categorize_source(source)
            events.append(
                WakeEvent(
                    timestamp=now,
                    source=source,
                    category=category,
                    description=line,
                )
            )
        return events

    def _parse_last_wake(self, output: str) -> Optional[WakeEvent]:
        """Parse the output of ``powercfg /lastwake``."""
        source_line = ""
        for line in output.splitlines():
            line = line.strip()
            if line.lower().startswith("wake source"):
                # e.g. "Wake Source: Device - USB Root Hub"
                parts = line.split(":", 1)
                if len(parts) == 2:
                    source_line = parts[1].strip()
                break
            # Some formats just have "Type: Wake" then "Wake History Count"
            if "device" in line.lower() or "timer" in line.lower():
                source_line = line
                break

        if not source_line:
            source_line = output.strip().splitlines()[0] if output.strip() else "Unknown"

        category = self.categorize_source(source_line)
        return WakeEvent(
            timestamp=datetime.now(),
            source=source_line,
            category=category,
            description=f"Last wake source: {source_line}",
        )
