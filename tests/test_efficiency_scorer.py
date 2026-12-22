"""Tests for src.analyzer.efficiency_scorer."""

from __future__ import annotations

import pytest

from src.analyzer.efficiency_scorer import EfficiencyScorer, EfficiencyReport


class TestComponentScorers:
    """Unit tests for each individual component scorer."""

    def test_drain_vs_workload_low_drain(self):
        """Low drain at any workload should score high."""
        score = EfficiencyScorer.score_drain_vs_workload(
            drain_rate_per_hour=2.0, avg_cpu_percent=10.0
        )
        assert score >= 90.0

    def test_drain_vs_workload_excessive_drain(self):
        """Very high drain at low workload should score low."""
        score = EfficiencyScorer.score_drain_vs_workload(
            drain_rate_per_hour=50.0, avg_cpu_percent=5.0
        )
        assert score <= 20.0

    def test_drain_vs_workload_zero_drain(self):
        score = EfficiencyScorer.score_drain_vs_workload(
            drain_rate_per_hour=0.0, avg_cpu_percent=50.0
        )
        assert score == 100.0

    def test_background_overhead_low(self):
        score = EfficiencyScorer.score_background_overhead(1.0)
        assert score == 100.0

    def test_background_overhead_high(self):
        score = EfficiencyScorer.score_background_overhead(45.0)
        assert score == 0.0

    def test_background_overhead_moderate(self):
        score = EfficiencyScorer.score_background_overhead(20.0)
        assert 20 <= score <= 70

    def test_wake_frequency_low(self):
        score = EfficiencyScorer.score_wake_frequency(0.5)
        assert score == 100.0

    def test_wake_frequency_high(self):
        score = EfficiencyScorer.score_wake_frequency(25.0)
        assert score == 0.0

    def test_cpu_freq_well_managed(self):
        """Freq matches utilization -> high score."""
        score = EfficiencyScorer.score_cpu_freq_management(
            current_freq_mhz=1500, max_freq_mhz=3000, cpu_utilization=50.0
        )
        assert score >= 80.0

    def test_cpu_freq_always_max(self):
        """Full freq at low utilization -> low score."""
        score = EfficiencyScorer.score_cpu_freq_management(
            current_freq_mhz=3000, max_freq_mhz=3000, cpu_utilization=5.0
        )
        assert score <= 40.0

    def test_cpu_freq_zero_max(self):
        """Max freq of 0 (edge case) -> default score."""
        score = EfficiencyScorer.score_cpu_freq_management(
            current_freq_mhz=0, max_freq_mhz=0, cpu_utilization=0
        )
        assert score == 50.0

    def test_power_plan_balanced(self):
        score = EfficiencyScorer.score_power_plan("Balanced", 30.0)
        assert score == 80.0

    def test_power_plan_high_perf_light_workload(self):
        score = EfficiencyScorer.score_power_plan("High Performance", 10.0)
        assert score <= 40.0

    def test_power_plan_power_saver_idle(self):
        score = EfficiencyScorer.score_power_plan("Power saver", 5.0)
        assert score == 100.0


class TestCompositeScore:
    """Integration tests for the full scoring pipeline."""

    def test_healthy_system(self):
        scorer = EfficiencyScorer()
        report = scorer.score(
            drain_rate_per_hour=5.0,
            avg_cpu_percent=15.0,
            background_cpu_total=2.0,
            wakes_per_hour=0.5,
            current_freq_mhz=1200,
            max_freq_mhz=3000,
            cpu_utilization=15.0,
            power_plan="Balanced",
        )
        assert isinstance(report, EfficiencyReport)
        assert report.overall_score >= 70
        assert report.status in ("Excellent", "Good")
        assert len(report.component_scores) == 5

    def test_poor_system(self):
        scorer = EfficiencyScorer()
        report = scorer.score(
            drain_rate_per_hour=40.0,
            avg_cpu_percent=10.0,
            background_cpu_total=35.0,
            wakes_per_hour=15.0,
            current_freq_mhz=3000,
            max_freq_mhz=3000,
            cpu_utilization=10.0,
            power_plan="High Performance",
        )
        assert report.overall_score < 50
        assert report.status in ("Fair", "Poor")
        assert len(report.recommendations) > 0

    def test_report_to_dict(self):
        scorer = EfficiencyScorer()
        report = scorer.score()
        d = report.to_dict()
        assert "overall_score" in d
        assert "component_scores" in d
        assert "status" in d
        assert "recommendations" in d

    def test_all_scores_in_range(self):
        """Every component score should be between 0 and 100."""
        scorer = EfficiencyScorer()
        report = scorer.score(
            drain_rate_per_hour=10.0,
            avg_cpu_percent=40.0,
            background_cpu_total=10.0,
            wakes_per_hour=5.0,
            current_freq_mhz=2000,
            max_freq_mhz=3500,
            cpu_utilization=40.0,
            power_plan="Balanced",
        )
        for name, score in report.component_scores.items():
            assert 0 <= score <= 100, f"{name} score out of range: {score}"
        assert 0 <= report.overall_score <= 100
