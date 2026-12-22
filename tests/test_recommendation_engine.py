"""Tests for src.optimizer.recommendation_engine."""

from __future__ import annotations

from datetime import datetime

import pytest

from src.analyzer.efficiency_scorer import EfficiencyReport, EfficiencyScorer
from src.monitor.process_power import ProcessPowerInfo
from src.monitor.wake_source_tracker import WakeCategory, WakeEvent
from src.optimizer.recommendation_engine import (
    Recommendation,
    RecommendationCategory,
    RecommendationEngine,
    Severity,
)


# ---------- helpers ----------

def _dummy_efficiency(score: float = 60.0) -> EfficiencyReport:
    return EfficiencyReport(
        overall_score=score,
        component_scores={
            "drain_vs_workload": score,
            "background_overhead": score,
            "wake_source_frequency": score,
            "cpu_freq_management": score,
            "power_plan": score,
        },
        status="Fair",
        recommendations=[],
    )


def _bg_process(name: str, cpu: float, score: float) -> ProcessPowerInfo:
    return ProcessPowerInfo(
        pid=1234,
        name=name,
        cpu_percent=cpu,
        memory_mb=200.0,
        io_bytes_per_sec=10000.0,
        power_impact_score=score,
        is_background=True,
    )


def _wake(source: str, count: int = 1) -> list:
    return [
        WakeEvent(
            timestamp=datetime.now(),
            source=source,
            category=WakeCategory.TIMER,
            description=f"Timer from {source}",
        )
        for _ in range(count)
    ]


# ---------- tests ----------

class TestRecommendationEngine:
    """Tests for the RecommendationEngine."""

    def test_process_recommendation(self):
        engine = RecommendationEngine()
        report = _dummy_efficiency()
        procs = [_bg_process("UpdateService.exe", cpu=15.0, score=12.0)]

        recs = engine.generate(report=report, top_processes=procs)
        proc_recs = [r for r in recs if r.category == RecommendationCategory.PROCESS]
        assert len(proc_recs) >= 1
        assert "UpdateService.exe" in proc_recs[0].description

    def test_power_plan_recommendation_high_perf_light(self):
        engine = RecommendationEngine()
        report = _dummy_efficiency()
        recs = engine.generate(
            report=report,
            active_plan="High Performance",
            workload_class="light",
        )
        plan_recs = [r for r in recs if r.category == RecommendationCategory.POWER_PLAN]
        assert len(plan_recs) >= 1
        assert "switch" in plan_recs[0].action.lower() or "Switch" in plan_recs[0].action

    def test_no_plan_rec_for_balanced(self):
        engine = RecommendationEngine()
        report = _dummy_efficiency()
        recs = engine.generate(
            report=report,
            active_plan="Balanced",
            workload_class="light",
        )
        plan_recs = [r for r in recs if r.category == RecommendationCategory.POWER_PLAN]
        assert len(plan_recs) == 0

    def test_wake_timer_recommendation(self):
        engine = RecommendationEngine()
        report = _dummy_efficiency()
        events = _wake("SomeApp.exe", count=3)

        recs = engine.generate(report=report, wake_events=events)
        wake_recs = [r for r in recs if r.category == RecommendationCategory.WAKE_TIMER]
        assert len(wake_recs) >= 1
        assert "SomeApp.exe" in wake_recs[0].description

    def test_display_recommendation_low_battery(self):
        engine = RecommendationEngine()
        report = _dummy_efficiency()
        recs = engine.generate(report=report, battery_percent=25.0)
        display_recs = [r for r in recs if r.category == RecommendationCategory.DISPLAY]
        assert len(display_recs) >= 1

    def test_no_display_rec_full_battery(self):
        engine = RecommendationEngine()
        report = _dummy_efficiency()
        recs = engine.generate(report=report, battery_percent=90.0)
        display_recs = [r for r in recs if r.category == RecommendationCategory.DISPLAY]
        assert len(display_recs) == 0

    def test_general_recommendation_always_present(self):
        engine = RecommendationEngine()
        report = _dummy_efficiency()
        recs = engine.generate(report=report)
        general = [r for r in recs if r.category == RecommendationCategory.GENERAL]
        assert len(general) >= 1

    def test_poor_score_triggers_high_general(self):
        engine = RecommendationEngine()
        report = _dummy_efficiency(score=30.0)
        recs = engine.generate(report=report)
        high_general = [
            r for r in recs
            if r.category == RecommendationCategory.GENERAL
            and r.severity == Severity.HIGH
        ]
        assert len(high_general) >= 1

    def test_recommendations_sorted_by_severity(self):
        engine = RecommendationEngine()
        report = _dummy_efficiency(score=30.0)
        procs = [_bg_process("HeavyBg.exe", cpu=20.0, score=15.0)]
        events = _wake("Timer.exe", count=4)

        recs = engine.generate(
            report=report,
            top_processes=procs,
            wake_events=events,
            battery_percent=15.0,
        )
        severity_order = {Severity.HIGH: 0, Severity.MEDIUM: 1, Severity.LOW: 2}
        for i in range(len(recs) - 1):
            assert severity_order[recs[i].severity] <= severity_order[recs[i + 1].severity]

    def test_recommendation_to_dict(self):
        rec = Recommendation(
            category=RecommendationCategory.PROCESS,
            severity=Severity.HIGH,
            description="Test",
            estimated_impact_minutes=30.0,
            action="Close test",
        )
        d = rec.to_dict()
        assert d["category"] == "PROCESS"
        assert d["severity"] == "HIGH"
        assert d["estimated_impact_minutes"] == 30.0
