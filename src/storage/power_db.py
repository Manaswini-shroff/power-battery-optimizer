"""SQLite storage for power telemetry data.

Provides a lightweight, file-based database for persisting battery
snapshots, power states, process power info, wake events, efficiency
scores, and optimization recommendations.
"""

from __future__ import annotations

import logging
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Generator, List, Optional

from src.monitor.battery_monitor import BatterySnapshot
from src.monitor.wake_source_tracker import WakeCategory, WakeEvent

logger = logging.getLogger(__name__)

_DEFAULT_DB_PATH = "power_optimizer.db"


class PowerDatabase:
    """SQLite database for storing power telemetry.

    Tables:
        * battery_snapshots
        * power_states
        * process_power
        * wake_events
        * efficiency_scores
        * recommendations

    Args:
        db_path: Path to the SQLite database file.  Use ``":memory:"``
            for an in-memory database (useful for testing).
    """

    def __init__(self, db_path: str = _DEFAULT_DB_PATH) -> None:
        self.db_path = db_path
        self._conn: Optional[sqlite3.Connection] = None
        self.init_db()

    # ------------------------------------------------------------------
    # Connection management
    # ------------------------------------------------------------------

    @contextmanager
    def _get_cursor(self) -> Generator[sqlite3.Cursor, None, None]:
        """Yield a cursor with automatic commit / rollback."""
        conn = self._get_connection()
        cursor = conn.cursor()
        try:
            yield cursor
            conn.commit()
        except sqlite3.Error:
            conn.rollback()
            raise

    def _get_connection(self) -> sqlite3.Connection:
        """Return (or create) the SQLite connection."""
        if self._conn is None:
            self._conn = sqlite3.connect(self.db_path)
            self._conn.row_factory = sqlite3.Row
        return self._conn

    def close(self) -> None:
        """Close the database connection."""
        if self._conn:
            self._conn.close()
            self._conn = None

    # ------------------------------------------------------------------
    # Schema initialisation
    # ------------------------------------------------------------------

    def init_db(self) -> None:
        """Create all tables if they do not already exist."""
        with self._get_cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS battery_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    percent REAL NOT NULL,
                    is_charging INTEGER NOT NULL,
                    power_plugged INTEGER NOT NULL,
                    drain_rate REAL NOT NULL,
                    estimated_minutes_remaining REAL NOT NULL
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS power_states (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    active_plan TEXT NOT NULL,
                    cpu_freq_current REAL NOT NULL,
                    cpu_freq_max REAL NOT NULL,
                    cpu_utilization REAL NOT NULL,
                    estimated_power_state TEXT NOT NULL
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS process_power (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    pid INTEGER NOT NULL,
                    name TEXT NOT NULL,
                    cpu_percent REAL NOT NULL,
                    memory_mb REAL NOT NULL,
                    io_bytes_per_sec REAL NOT NULL,
                    power_impact_score REAL NOT NULL,
                    is_background INTEGER NOT NULL
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS wake_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    source TEXT NOT NULL,
                    category TEXT NOT NULL,
                    description TEXT NOT NULL
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS efficiency_scores (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    overall_score REAL NOT NULL,
                    component_scores TEXT NOT NULL,
                    status TEXT NOT NULL,
                    recommendations TEXT NOT NULL
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS recommendations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    category TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    description TEXT NOT NULL,
                    estimated_impact_minutes REAL NOT NULL,
                    action TEXT NOT NULL
                )
            """)
        logger.debug("Database initialised at %s", self.db_path)

    # ------------------------------------------------------------------
    # Battery snapshots
    # ------------------------------------------------------------------

    def store_snapshot(self, snapshot: BatterySnapshot) -> None:
        """Persist a single battery snapshot."""
        with self._get_cursor() as cur:
            cur.execute(
                """
                INSERT INTO battery_snapshots
                    (timestamp, percent, is_charging, power_plugged,
                     drain_rate, estimated_minutes_remaining)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    snapshot.timestamp.isoformat(),
                    snapshot.percent,
                    int(snapshot.is_charging),
                    int(snapshot.power_plugged),
                    snapshot.drain_rate,
                    snapshot.estimated_minutes_remaining,
                ),
            )

    def query_snapshots(
        self,
        start: Optional[datetime] = None,
        end: Optional[datetime] = None,
    ) -> List[BatterySnapshot]:
        """Retrieve battery snapshots within a time range.

        Args:
            start: Inclusive start time (default: beginning of data).
            end: Inclusive end time (default: now).

        Returns:
            List of BatterySnapshot objects ordered chronologically.
        """
        query = "SELECT * FROM battery_snapshots WHERE 1=1"
        params: list = []
        if start:
            query += " AND timestamp >= ?"
            params.append(start.isoformat())
        if end:
            query += " AND timestamp <= ?"
            params.append(end.isoformat())
        query += " ORDER BY timestamp"

        with self._get_cursor() as cur:
            cur.execute(query, params)
            rows = cur.fetchall()

        return [
            BatterySnapshot(
                timestamp=datetime.fromisoformat(row["timestamp"]),
                percent=row["percent"],
                is_charging=bool(row["is_charging"]),
                power_plugged=bool(row["power_plugged"]),
                drain_rate=row["drain_rate"],
                estimated_minutes_remaining=row["estimated_minutes_remaining"],
            )
            for row in rows
        ]

    def get_drain_history(self, hours: int = 24) -> List[BatterySnapshot]:
        """Retrieve snapshots from the last *hours* hours."""
        start = datetime.now() - timedelta(hours=hours)
        return self.query_snapshots(start=start)

    # ------------------------------------------------------------------
    # Wake events
    # ------------------------------------------------------------------

    def store_wake_event(self, event: WakeEvent) -> None:
        """Persist a wake event."""
        with self._get_cursor() as cur:
            cur.execute(
                """
                INSERT INTO wake_events
                    (timestamp, source, category, description)
                VALUES (?, ?, ?, ?)
                """,
                (
                    event.timestamp.isoformat(),
                    event.source,
                    event.category.value,
                    event.description,
                ),
            )

    def query_wake_events(
        self,
        start: Optional[datetime] = None,
        end: Optional[datetime] = None,
    ) -> List[WakeEvent]:
        """Retrieve wake events within a time range."""
        query = "SELECT * FROM wake_events WHERE 1=1"
        params: list = []
        if start:
            query += " AND timestamp >= ?"
            params.append(start.isoformat())
        if end:
            query += " AND timestamp <= ?"
            params.append(end.isoformat())
        query += " ORDER BY timestamp"

        with self._get_cursor() as cur:
            cur.execute(query, params)
            rows = cur.fetchall()

        return [
            WakeEvent(
                timestamp=datetime.fromisoformat(row["timestamp"]),
                source=row["source"],
                category=WakeCategory(row["category"]),
                description=row["description"],
            )
            for row in rows
        ]

    # ------------------------------------------------------------------
    # Efficiency scores
    # ------------------------------------------------------------------

    def store_efficiency_score(
        self,
        overall_score: float,
        component_scores: str,
        status: str,
        recommendations: str,
    ) -> None:
        """Persist an efficiency score record.

        Args:
            overall_score: Composite score (0-100).
            component_scores: JSON string of per-component scores.
            status: Status label.
            recommendations: JSON string of recommendation list.
        """
        with self._get_cursor() as cur:
            cur.execute(
                """
                INSERT INTO efficiency_scores
                    (timestamp, overall_score, component_scores,
                     status, recommendations)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    datetime.now().isoformat(),
                    overall_score,
                    component_scores,
                    status,
                    recommendations,
                ),
            )

    # ------------------------------------------------------------------
    # Recommendations
    # ------------------------------------------------------------------

    def store_recommendation(
        self,
        category: str,
        severity: str,
        description: str,
        estimated_impact_minutes: float,
        action: str,
    ) -> None:
        """Persist a single recommendation."""
        with self._get_cursor() as cur:
            cur.execute(
                """
                INSERT INTO recommendations
                    (timestamp, category, severity, description,
                     estimated_impact_minutes, action)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    datetime.now().isoformat(),
                    category,
                    severity,
                    description,
                    estimated_impact_minutes,
                    action,
                ),
            )

    # ------------------------------------------------------------------
    # Maintenance
    # ------------------------------------------------------------------

    def cleanup(self, days: int = 30) -> int:
        """Delete records older than *days* days.

        Returns:
            Total number of rows deleted.
        """
        cutoff = (datetime.now() - timedelta(days=days)).isoformat()
        total = 0
        tables = [
            "battery_snapshots",
            "power_states",
            "process_power",
            "wake_events",
            "efficiency_scores",
            "recommendations",
        ]
        with self._get_cursor() as cur:
            for table in tables:
                cur.execute(
                    f"DELETE FROM {table} WHERE timestamp < ?",
                    (cutoff,),
                )
                total += cur.rowcount
        logger.info("Cleaned up %d rows older than %d days.", total, days)
        return total
