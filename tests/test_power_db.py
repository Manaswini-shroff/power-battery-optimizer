"""Tests for src.storage.power_db using an in-memory SQLite database."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest

from src.monitor.battery_monitor import BatterySnapshot
from src.monitor.wake_source_tracker import WakeCategory, WakeEvent
from src.storage.power_db import PowerDatabase


# ---------- fixtures ----------

@pytest.fixture
def db():
    """Provide a fresh in-memory PowerDatabase for each test."""
    database = PowerDatabase(db_path=":memory:")
    yield database
    database.close()


# ---------- BatterySnapshot CRUD ----------

class TestBatterySnapshotCRUD:
    """Tests for storing and querying battery snapshots."""

    def test_store_and_query_snapshot(self, db):
        snap = BatterySnapshot(
            timestamp=datetime(2025, 6, 15, 12, 0, 0),
            percent=72.5,
            is_charging=False,
            power_plugged=False,
            drain_rate=0.15,
            estimated_minutes_remaining=483.0,
        )
        db.store_snapshot(snap)
        results = db.query_snapshots()

        assert len(results) == 1
        assert results[0].percent == 72.5
        assert results[0].power_plugged is False
        assert results[0].drain_rate == pytest.approx(0.15)

    def test_query_with_time_range(self, db):
        base = datetime(2025, 6, 15, 10, 0, 0)
        for i in range(5):
            db.store_snapshot(
                BatterySnapshot(
                    timestamp=base + timedelta(hours=i),
                    percent=90.0 - i * 5,
                    is_charging=False,
                    power_plugged=False,
                    drain_rate=0.08,
                    estimated_minutes_remaining=600,
                )
            )
        # Query only hours 1-3
        start = base + timedelta(hours=1)
        end = base + timedelta(hours=3)
        results = db.query_snapshots(start=start, end=end)
        assert len(results) == 3

    def test_multiple_snapshots_ordered(self, db):
        base = datetime(2025, 6, 15, 10, 0, 0)
        for i in range(3):
            db.store_snapshot(
                BatterySnapshot(
                    timestamp=base + timedelta(minutes=i * 10),
                    percent=100.0 - i,
                    is_charging=False,
                    power_plugged=False,
                    drain_rate=0.1,
                    estimated_minutes_remaining=500,
                )
            )
        results = db.query_snapshots()
        assert len(results) == 3
        assert results[0].percent > results[-1].percent

    def test_get_drain_history(self, db):
        """get_drain_history should filter by hours from now."""
        # Insert a snapshot 48 hours ago and one now
        old = BatterySnapshot(
            timestamp=datetime.now() - timedelta(hours=48),
            percent=50.0,
            is_charging=False,
            power_plugged=False,
            drain_rate=0.1,
            estimated_minutes_remaining=300,
        )
        recent = BatterySnapshot(
            timestamp=datetime.now(),
            percent=80.0,
            is_charging=False,
            power_plugged=False,
            drain_rate=0.1,
            estimated_minutes_remaining=500,
        )
        db.store_snapshot(old)
        db.store_snapshot(recent)

        results = db.get_drain_history(hours=24)
        assert len(results) == 1
        assert results[0].percent == 80.0


# ---------- WakeEvent CRUD ----------

class TestWakeEventCRUD:
    """Tests for storing and querying wake events."""

    def test_store_and_query_wake_event(self, db):
        event = WakeEvent(
            timestamp=datetime(2025, 6, 15, 3, 0, 0),
            source="UpdateOrchestrator",
            category=WakeCategory.TIMER,
            description="Scheduled update check",
        )
        db.store_wake_event(event)
        results = db.query_wake_events()

        assert len(results) == 1
        assert results[0].source == "UpdateOrchestrator"
        assert results[0].category == WakeCategory.TIMER

    def test_query_wake_events_range(self, db):
        base = datetime(2025, 6, 15, 0, 0, 0)
        for i in range(4):
            db.store_wake_event(
                WakeEvent(
                    timestamp=base + timedelta(hours=i),
                    source=f"Source_{i}",
                    category=WakeCategory.DEVICE,
                    description=f"Wake {i}",
                )
            )
        results = db.query_wake_events(
            start=base + timedelta(hours=1),
            end=base + timedelta(hours=2),
        )
        assert len(results) == 2


# ---------- Efficiency & Recommendations ----------

class TestEfficiencyAndRecommendations:

    def test_store_efficiency_score(self, db):
        db.store_efficiency_score(
            overall_score=78.5,
            component_scores=json.dumps({"drain": 80, "bg": 70}),
            status="Good",
            recommendations=json.dumps(["Reduce background apps"]),
        )
        # No query API; just ensure no exception is raised

    def test_store_recommendation(self, db):
        db.store_recommendation(
            category="PROCESS",
            severity="HIGH",
            description="Close heavy process",
            estimated_impact_minutes=45.0,
            action="Close HeavyApp.exe",
        )
        # No exception → success


# ---------- Cleanup ----------

class TestCleanup:

    def test_cleanup_removes_old_data(self, db):
        old = BatterySnapshot(
            timestamp=datetime.now() - timedelta(days=60),
            percent=50.0,
            is_charging=False,
            power_plugged=False,
            drain_rate=0.1,
            estimated_minutes_remaining=300,
        )
        db.store_snapshot(old)
        assert len(db.query_snapshots()) == 1

        deleted = db.cleanup(days=30)
        assert deleted >= 1
        assert len(db.query_snapshots()) == 0

    def test_cleanup_keeps_recent_data(self, db):
        recent = BatterySnapshot(
            timestamp=datetime.now(),
            percent=80.0,
            is_charging=False,
            power_plugged=False,
            drain_rate=0.1,
            estimated_minutes_remaining=500,
        )
        db.store_snapshot(recent)
        db.cleanup(days=30)
        assert len(db.query_snapshots()) == 1
