"""Per-process power / CPU impact estimation.

Scans running processes via psutil and computes a weighted power-impact
score for each one, enabling identification of power-hungry applications.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import List, Optional

import psutil

logger = logging.getLogger(__name__)

# Weights for the composite power-impact score.
_CPU_WEIGHT = 0.60
_IO_WEIGHT = 0.25
_MEM_WEIGHT = 0.15

# System-critical processes that should never be flagged for optimization.
SYSTEM_ALLOWLIST = frozenset({
    "system",
    "system idle process",
    "registry",
    "smss.exe",
    "csrss.exe",
    "wininit.exe",
    "services.exe",
    "lsass.exe",
    "svchost.exe",
    "winlogon.exe",
    "dwm.exe",
    "explorer.exe",
    "fontdrvhost.exe",
    "memory compression",
})


@dataclass
class ProcessPowerInfo:
    """Power-related information for a single process.

    Attributes:
        pid: Process identifier.
        name: Process executable name.
        cpu_percent: CPU usage percentage.
        memory_mb: Resident memory in megabytes.
        io_bytes_per_sec: Combined read+write I/O rate (bytes/s).
        power_impact_score: Composite power-impact score (0-100).
        is_background: Whether the process appears to be a background service.
    """

    pid: int
    name: str
    cpu_percent: float
    memory_mb: float
    io_bytes_per_sec: float
    power_impact_score: float
    is_background: bool

    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "pid": self.pid,
            "name": self.name,
            "cpu_percent": round(self.cpu_percent, 2),
            "memory_mb": round(self.memory_mb, 2),
            "io_bytes_per_sec": round(self.io_bytes_per_sec, 2),
            "power_impact_score": round(self.power_impact_score, 2),
            "is_background": self.is_background,
        }


class ProcessPowerMonitor:
    """Monitors per-process resource usage and computes power-impact scores.

    The impact score is a weighted combination of CPU usage (60%),
    I/O throughput (25%), and memory footprint (15%), each normalized
    to a 0-100 scale before weighting.
    """

    def __init__(self) -> None:
        # Warm-up call: psutil.cpu_percent returns 0.0 on the first call
        # for each process, so we do a preliminary pass.
        try:
            for proc in psutil.process_iter(["cpu_percent"]):
                pass
        except (psutil.Error, OSError):
            pass

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get_all_processes(self) -> List[ProcessPowerInfo]:
        """Return power-impact info for every accessible process.

        Processes that cannot be read (access denied, zombie, etc.)
        are silently skipped.
        """
        infos: List[ProcessPowerInfo] = []
        for proc in psutil.process_iter(
            ["pid", "name", "cpu_percent", "memory_info",
             "io_counters", "num_threads", "status"]
        ):
            info = self._build_info(proc)
            if info is not None:
                infos.append(info)
        return infos

    def get_top_processes(self, n: int = 10) -> List[ProcessPowerInfo]:
        """Return the top *n* processes ranked by power-impact score."""
        all_procs = self.get_all_processes()
        all_procs.sort(key=lambda p: p.power_impact_score, reverse=True)
        return all_procs[:n]

    def get_background_power_hogs(
        self, threshold: float = 5.0
    ) -> List[ProcessPowerInfo]:
        """Return background processes whose impact score exceeds *threshold*."""
        return [
            p for p in self.get_all_processes()
            if p.is_background and p.power_impact_score >= threshold
        ]

    @staticmethod
    def is_system_critical(process_name: str) -> bool:
        """Check whether a process is on the system-critical allowlist."""
        return process_name.lower() in SYSTEM_ALLOWLIST

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _build_info(self, proc: psutil.Process) -> Optional[ProcessPowerInfo]:
        """Build a ProcessPowerInfo from a psutil Process object."""
        try:
            pinfo = proc.info
            pid: int = pinfo["pid"]
            name: str = pinfo.get("name") or "Unknown"
            cpu_pct: float = pinfo.get("cpu_percent") or 0.0

            mem_info = pinfo.get("memory_info")
            memory_mb = (mem_info.rss / (1024 * 1024)) if mem_info else 0.0

            io = pinfo.get("io_counters")
            io_bytes = (
                (io.read_bytes + io.write_bytes) if io else 0.0
            )

            # Normalize components to 0-100 scale
            cpu_norm = min(cpu_pct, 100.0)
            io_norm = min(io_bytes / 1_000_000, 100.0)   # 1 MB/s = 100
            mem_norm = min(memory_mb / 40.0, 100.0)       # 4 GB = 100

            score = (
                cpu_norm * _CPU_WEIGHT
                + io_norm * _IO_WEIGHT
                + mem_norm * _MEM_WEIGHT
            )

            is_bg = self._is_background(proc)

            return ProcessPowerInfo(
                pid=pid,
                name=name,
                cpu_percent=cpu_pct,
                memory_mb=memory_mb,
                io_bytes_per_sec=io_bytes,
                power_impact_score=round(score, 2),
                is_background=is_bg,
            )
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            return None
        except Exception as exc:  # pragma: no cover
            logger.debug("Skipping process: %s", exc)
            return None

    @staticmethod
    def _is_background(proc: psutil.Process) -> bool:
        """Heuristic to determine if a process is running in the background.

        A process is considered background if it has no visible window
        (session ID 0 on Windows services) or is a known service host.
        """
        try:
            # Session 0 on Windows is the services session
            if hasattr(proc, "sessionid") and callable(proc.sessionid):
                if proc.sessionid() == 0:
                    return True
            name = (proc.name() or "").lower()
            if name in ("svchost.exe", "taskhost.exe", "taskhostw.exe"):
                return True
            # Processes with no terminal are likely background
            if proc.status() == psutil.STATUS_IDLE:
                return True
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
        return False
