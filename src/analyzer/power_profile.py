"""Build power consumption profiles per workload type.

Profiles represent the average resource usage and estimated drain rate
for different workload categories (idle, light, heavy) so that the
current workload can be classified and compared.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import List, Optional

import psutil

logger = logging.getLogger(__name__)


@dataclass
class PowerProfile:
    """Captured power profile for a specific workload type.

    Attributes:
        name: Profile label (e.g. ``"idle"``, ``"light"``, ``"heavy"``).
        avg_cpu_percent: Average CPU utilization during profiling.
        avg_memory_percent: Average memory utilization.
        avg_io_rate: Average combined disk I/O in bytes/s.
        avg_drain_rate: Estimated battery drain rate in %/hour.
        duration_minutes: Duration over which the profile was captured.
    """

    name: str
    avg_cpu_percent: float
    avg_memory_percent: float
    avg_io_rate: float
    avg_drain_rate: float
    duration_minutes: float

    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "name": self.name,
            "avg_cpu_percent": round(self.avg_cpu_percent, 2),
            "avg_memory_percent": round(self.avg_memory_percent, 2),
            "avg_io_rate": round(self.avg_io_rate, 2),
            "avg_drain_rate": round(self.avg_drain_rate, 2),
            "duration_minutes": round(self.duration_minutes, 2),
        }


# Reference drain-rate multipliers per profile (% / hour) used when
# actual battery data is unavailable.
_REFERENCE_DRAIN_RATES = {
    "idle": 3.0,
    "light": 8.0,
    "heavy": 20.0,
}


class PowerProfiler:
    """Builds and classifies workload power profiles.

    Can either capture a live profile by sampling system metrics over a
    period, or accept pre-built profiles for classification.
    """

    def __init__(self) -> None:
        self._profiles: List[PowerProfile] = []

    # ------------------------------------------------------------------
    # Profile construction
    # ------------------------------------------------------------------

    def capture_profile(
        self,
        name: str,
        duration_seconds: int = 60,
        sample_interval: float = 2.0,
    ) -> PowerProfile:
        """Capture a live profile by sampling system metrics.

        Args:
            name: Label for this profile (e.g. ``"idle"``).
            duration_seconds: How long to sample.
            sample_interval: Seconds between samples.

        Returns:
            A PowerProfile summarizing the captured data.
        """
        cpu_samples: List[float] = []
        mem_samples: List[float] = []
        io_samples: List[float] = []

        io_start = psutil.disk_io_counters()
        start_time = time.time()

        while time.time() - start_time < duration_seconds:
            cpu_samples.append(psutil.cpu_percent(interval=sample_interval))
            mem_samples.append(psutil.virtual_memory().percent)
            io_now = psutil.disk_io_counters()
            if io_start and io_now:
                elapsed = time.time() - start_time
                if elapsed > 0:
                    total_io = (
                        (io_now.read_bytes - io_start.read_bytes)
                        + (io_now.write_bytes - io_start.write_bytes)
                    )
                    io_samples.append(total_io / elapsed)

        avg_cpu = sum(cpu_samples) / len(cpu_samples) if cpu_samples else 0.0
        avg_mem = sum(mem_samples) / len(mem_samples) if mem_samples else 0.0
        avg_io = sum(io_samples) / len(io_samples) if io_samples else 0.0
        drain = self._estimate_drain_rate(avg_cpu, name)

        profile = PowerProfile(
            name=name,
            avg_cpu_percent=avg_cpu,
            avg_memory_percent=avg_mem,
            avg_io_rate=avg_io,
            avg_drain_rate=drain,
            duration_minutes=duration_seconds / 60.0,
        )
        self._profiles.append(profile)
        return profile

    def build_profile_from_values(
        self,
        name: str,
        avg_cpu: float,
        avg_memory: float,
        avg_io: float,
        avg_drain: float,
        duration_minutes: float,
    ) -> PowerProfile:
        """Create a profile from pre-computed values (e.g. from storage).

        Returns:
            A PowerProfile instance.
        """
        profile = PowerProfile(
            name=name,
            avg_cpu_percent=avg_cpu,
            avg_memory_percent=avg_memory,
            avg_io_rate=avg_io,
            avg_drain_rate=avg_drain,
            duration_minutes=duration_minutes,
        )
        self._profiles.append(profile)
        return profile

    # ------------------------------------------------------------------
    # Classification
    # ------------------------------------------------------------------

    def classify_workload(self, cpu_percent: float) -> str:
        """Classify a CPU utilization reading into a workload category.

        Args:
            cpu_percent: Current CPU utilization (0-100).

        Returns:
            One of ``"idle"``, ``"light"``, ``"heavy"``.
        """
        if cpu_percent < 10.0:
            return "idle"
        if cpu_percent < 50.0:
            return "light"
        return "heavy"

    def get_matching_profile(
        self, cpu_percent: float
    ) -> Optional[PowerProfile]:
        """Return the stored profile matching the current workload class.

        Returns:
            The matching PowerProfile, or None if not found.
        """
        label = self.classify_workload(cpu_percent)
        for profile in self._profiles:
            if profile.name == label:
                return profile
        return None

    def get_all_profiles(self) -> List[PowerProfile]:
        """Return all stored profiles."""
        return list(self._profiles)

    # ------------------------------------------------------------------
    # Reference profiles
    # ------------------------------------------------------------------

    @staticmethod
    def create_reference_profiles() -> List[PowerProfile]:
        """Return a set of reference profiles for comparison.

        These represent typical values for each workload tier on a
        modern ultrabook-class laptop.
        """
        return [
            PowerProfile(
                name="idle",
                avg_cpu_percent=2.0,
                avg_memory_percent=35.0,
                avg_io_rate=50_000.0,
                avg_drain_rate=3.0,
                duration_minutes=60.0,
            ),
            PowerProfile(
                name="light",
                avg_cpu_percent=20.0,
                avg_memory_percent=55.0,
                avg_io_rate=500_000.0,
                avg_drain_rate=8.0,
                duration_minutes=60.0,
            ),
            PowerProfile(
                name="heavy",
                avg_cpu_percent=75.0,
                avg_memory_percent=70.0,
                avg_io_rate=5_000_000.0,
                avg_drain_rate=20.0,
                duration_minutes=60.0,
            ),
        ]

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _estimate_drain_rate(avg_cpu: float, profile_name: str) -> float:
        """Estimate drain rate when no real battery data is available.

        Uses a simple model: base drain rate for the profile tier,
        scaled linearly by CPU usage.
        """
        base = _REFERENCE_DRAIN_RATES.get(profile_name, 8.0)
        cpu_factor = 1.0 + (avg_cpu / 100.0)
        return base * cpu_factor
