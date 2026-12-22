"""Tests for the HTML power report generator."""

import os
import tempfile
import unittest
from datetime import datetime

from src.analyzer.drain_analyzer import DrainReport
from src.analyzer.efficiency_scorer import EfficiencyReport
from src.optimizer.recommendation_engine import (
    Recommendation,
    RecommendationCategory,
    Severity,
)
from src.reporter.html_power_report import HTMLPowerReport


def _make_drain_report(**overrides) -> DrainReport:
    """Create a DrainReport with sensible defaults."""
    defaults = dict(
        average_drain_rate=8.5,
        peak_drain_rate=15.2,
        peak_drain_time=datetime(2025, 1, 15, 14, 30),
        estimated_battery_life_hours=6.2,
        drain_by_hour={"10:00": 7.5, "11:00": 9.0, "12:00": 12.3},
        anomalies=[(datetime(2025, 1, 15, 12, 5), 6.0)],
        total_snapshots=120,
        analysis_duration_minutes=180.0,
    )
    defaults.update(overrides)
    return DrainReport(**defaults)


def _make_efficiency_report(**overrides) -> EfficiencyReport:
    """Create an EfficiencyReport with sensible defaults."""
    defaults = dict(
        overall_score=72.0,
        component_scores={
            "drain_vs_workload": 65.0,
            "background_overhead": 80.0,
            "wake_source_frequency": 70.0,
            "cpu_freq_management": 85.0,
            "power_plan": 60.0,
        },
        status="Good",
        recommendations=["Check background apps"],
    )
    defaults.update(overrides)
    return EfficiencyReport(**defaults)


def _make_recommendations() -> list[Recommendation]:
    """Create a small list of test recommendations."""
    return [
        Recommendation(
            category=RecommendationCategory.PROCESS,
            severity=Severity.HIGH,
            description="OneDrive is using 12% CPU in background.",
            estimated_impact_minutes=30.0,
            action="Close OneDrive",
        ),
        Recommendation(
            category=RecommendationCategory.DISPLAY,
            severity=Severity.LOW,
            description="Reduce brightness to conserve battery.",
            estimated_impact_minutes=20.0,
            action="Lower brightness to 50%",
        ),
    ]


class TestHTMLPowerReportGeneration(unittest.TestCase):
    """Core generation tests."""

    def setUp(self):
        self.reporter = HTMLPowerReport()
        self.drain = _make_drain_report()
        self.efficiency = _make_efficiency_report()
        self.recs = _make_recommendations()

    def test_generate_returns_html(self):
        output = self.reporter.generate(self.drain, self.efficiency, self.recs)
        self.assertIn("<!DOCTYPE html>", output)
        self.assertIn("</html>", output)

    def test_contains_battery_section(self):
        output = self.reporter.generate(self.drain, self.efficiency, self.recs)
        self.assertIn("Battery Drain Analysis", output)
        self.assertIn("8.5", output)  # avg drain rate
        self.assertIn("15.2", output)  # peak drain rate

    def test_contains_efficiency_section(self):
        output = self.reporter.generate(self.drain, self.efficiency, self.recs)
        self.assertIn("Power Efficiency Score", output)
        self.assertIn("72", output)  # overall score
        self.assertIn("Good", output)  # status

    def test_contains_recommendations(self):
        output = self.reporter.generate(self.drain, self.efficiency, self.recs)
        self.assertIn("Recommendations", output)
        self.assertIn("OneDrive", output)
        self.assertIn("HIGH", output)

    def test_contains_anomalies(self):
        output = self.reporter.generate(self.drain, self.efficiency, self.recs)
        self.assertIn("Anomalies", output)
        self.assertIn("6.0%", output)


class TestProcessTable(unittest.TestCase):
    """Test the process table rendering."""

    def test_process_table_included(self):
        reporter = HTMLPowerReport()
        processes = [
            {"name": "chrome.exe", "pid": 1234, "cpu_percent": 15.3, "power_impact": 8.5},
            {"name": "teams.exe", "pid": 5678, "cpu_percent": 8.1, "power_impact": 4.2},
        ]
        output = reporter.generate(
            _make_drain_report(),
            _make_efficiency_report(),
            _make_recommendations(),
            processes=processes,
        )
        self.assertIn("Power-Hungry Processes", output)
        self.assertIn("chrome.exe", output)
        self.assertIn("teams.exe", output)
        self.assertIn("1234", output)


class TestEmptyData(unittest.TestCase):
    """Test with minimal / empty data."""

    def test_no_drain_data(self):
        reporter = HTMLPowerReport()
        drain = DrainReport(
            average_drain_rate=0.0,
            peak_drain_rate=0.0,
            peak_drain_time=None,
            estimated_battery_life_hours=-1.0,
            drain_by_hour={},
            anomalies=[],
            total_snapshots=0,
            analysis_duration_minutes=0.0,
        )
        eff = _make_efficiency_report()
        output = reporter.generate(drain, eff, [])
        self.assertIn("<!DOCTYPE html>", output)
        self.assertIn("No recommendations", output)


class TestFileOutput(unittest.TestCase):
    """Test writing HTML to a file."""

    def test_output_path_writes_file(self):
        reporter = HTMLPowerReport()
        with tempfile.NamedTemporaryFile(
            suffix=".html", delete=False, mode="w"
        ) as tmp:
            tmp_path = tmp.name

        try:
            html_content = reporter.generate(
                _make_drain_report(),
                _make_efficiency_report(),
                _make_recommendations(),
                output_path=tmp_path,
            )
            self.assertTrue(os.path.exists(tmp_path))
            with open(tmp_path, "r", encoding="utf-8") as fh:
                on_disk = fh.read()
            self.assertEqual(html_content, on_disk)
        finally:
            os.unlink(tmp_path)

    def test_save_method(self):
        reporter = HTMLPowerReport()
        html_content = reporter.generate(
            _make_drain_report(),
            _make_efficiency_report(),
            _make_recommendations(),
        )
        with tempfile.NamedTemporaryFile(
            suffix=".html", delete=False, mode="w"
        ) as tmp:
            tmp_path = tmp.name

        try:
            reporter.save(html_content, tmp_path)
            with open(tmp_path, "r", encoding="utf-8") as fh:
                on_disk = fh.read()
            self.assertEqual(html_content, on_disk)
        finally:
            os.unlink(tmp_path)


class TestSectionRenderers(unittest.TestCase):
    """Test individual section renderers."""

    def test_header(self):
        hdr = HTMLPowerReport._render_header()
        self.assertIn("Power", hdr)
        self.assertIn("header", hdr)

    def test_footer(self):
        ftr = HTMLPowerReport._render_footer()
        self.assertIn("footer", ftr)
        self.assertIn("Power Battery Optimizer", ftr)


if __name__ == "__main__":
    unittest.main()
