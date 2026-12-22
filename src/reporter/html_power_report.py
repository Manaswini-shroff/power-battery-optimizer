"""HTML report generator for power and battery analysis.

Generates self-contained HTML reports with charts showing battery
drain trends, power efficiency scores, and optimization recommendations.
All CSS is embedded inline so the report can be opened without any
external resources.
"""

from __future__ import annotations

import html
import time
from typing import Any, Dict, List, Optional

from src.analyzer.drain_analyzer import DrainReport
from src.analyzer.efficiency_scorer import EfficiencyReport
from src.optimizer.recommendation_engine import Recommendation


class HTMLPowerReport:
    """Self-contained HTML report generator for power analysis.

    Takes a :class:`DrainReport`, an :class:`EfficiencyReport`, and a
    list of :class:`Recommendation` objects, then renders a single
    HTML file with embedded CSS.

    Example::

        report = HTMLPowerReport()
        html = report.generate(drain_rpt, eff_rpt, recs)
        report.save(html, "power_report.html")
    """

    def generate(
        self,
        drain_report: DrainReport,
        efficiency_report: EfficiencyReport,
        recommendations: List[Recommendation],
        processes: Optional[List[Dict[str, Any]]] = None,
        output_path: Optional[str] = None,
    ) -> str:
        """Generate a complete HTML power analysis report.

        Args:
            drain_report: Battery drain analysis data.
            efficiency_report: Power efficiency scoring data.
            recommendations: Prioritized optimization recommendations.
            processes: Optional list of power-hungry process dicts with
                keys ``name``, ``pid``, ``cpu_percent``, ``power_impact``.
            output_path: If provided, write the HTML to this path.

        Returns:
            Self-contained HTML string.
        """
        sections = [
            self._render_header(),
            self._render_battery_section(drain_report),
            self._render_efficiency_section(efficiency_report),
            self._render_recommendations_section(recommendations),
        ]

        if processes:
            sections.append(self._render_process_table(processes))

        sections.append(self._render_footer())

        body = "\n".join(sections)
        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        full_html = self._wrap_html(body, timestamp)

        if output_path:
            with open(output_path, "w", encoding="utf-8") as fh:
                fh.write(full_html)

        return full_html

    @staticmethod
    def save(html_content: str, filepath: str) -> None:
        """Write *html_content* to *filepath*.

        Args:
            html_content: The rendered HTML string.
            filepath: Destination file path.
        """
        with open(filepath, "w", encoding="utf-8") as fh:
            fh.write(html_content)

    # ------------------------------------------------------------------ #
    #  Section renderers                                                   #
    # ------------------------------------------------------------------ #

    @staticmethod
    def _render_header() -> str:
        """Render the report header banner."""
        return (
            '<div class="header">\n'
            "  <h1>Power &amp; Battery Analysis Report</h1>\n"
            '  <p class="subtitle">Comprehensive power health assessment</p>\n'
            "</div>"
        )

    @staticmethod
    def _render_battery_section(drain_report: DrainReport) -> str:
        """Render the battery drain analysis section with CSS bar charts.

        Shows average/peak drain rates, estimated battery life, and
        an hourly drain bar chart.
        """
        d = drain_report
        est_life = (
            f"{d.estimated_battery_life_hours:.1f} hrs"
            if d.estimated_battery_life_hours > 0
            else "N/A (charging or no data)"
        )

        # Build hourly bar chart
        bars_html = ""
        if d.drain_by_hour:
            max_rate = max(d.drain_by_hour.values()) if d.drain_by_hour else 1
            max_rate = max(max_rate, 0.1)  # avoid div-by-zero
            for hour, rate in sorted(d.drain_by_hour.items()):
                pct = min((rate / max_rate) * 100, 100)
                color = (
                    "var(--color-green)" if rate < 5
                    else "var(--color-yellow)" if rate < 10
                    else "var(--color-red)"
                )
                bars_html += (
                    f'<div class="bar-row">\n'
                    f'  <span class="bar-label">{html.escape(hour)}</span>\n'
                    f'  <div class="bar-track">\n'
                    f'    <div class="bar-fill" style="width:{pct:.1f}%;'
                    f'background:{color}"></div>\n'
                    f'  </div>\n'
                    f'  <span class="bar-value">{rate:.1f}%/hr</span>\n'
                    f'</div>\n'
                )

        anomaly_html = ""
        if d.anomalies:
            items = "".join(
                f"<li>{t.strftime('%H:%M:%S')} &mdash; {drop:.1f}% drop</li>\n"
                for t, drop in d.anomalies
            )
            anomaly_html = (
                '<div class="anomaly-box">\n'
                f"  <strong>Anomalies detected ({len(d.anomalies)}):</strong>\n"
                f"  <ul>{items}</ul>\n"
                "</div>"
            )

        return (
            '<div class="section">\n'
            "  <h2>Battery Drain Analysis</h2>\n"
            '  <div class="metric-grid">\n'
            f'    <div class="metric-card"><div class="label">Avg Drain Rate</div>'
            f'<div class="value">{d.average_drain_rate:.1f}%/hr</div></div>\n'
            f'    <div class="metric-card"><div class="label">Peak Drain Rate</div>'
            f'<div class="value">{d.peak_drain_rate:.1f}%/hr</div></div>\n'
            f'    <div class="metric-card"><div class="label">Est. Battery Life</div>'
            f'<div class="value">{est_life}</div></div>\n'
            f'    <div class="metric-card"><div class="label">Snapshots Analyzed</div>'
            f'<div class="value">{d.total_snapshots}</div></div>\n'
            "  </div>\n"
            '  <h3>Hourly Drain Rate</h3>\n'
            f'  <div class="bar-chart">{bars_html}</div>\n'
            f"  {anomaly_html}\n"
            "</div>"
        )

    @staticmethod
    def _render_efficiency_section(
        efficiency_report: EfficiencyReport,
    ) -> str:
        """Render the efficiency score gauge and component breakdown."""
        score = efficiency_report.overall_score
        status = efficiency_report.status

        # Determine gauge colour
        if score >= 70:
            gauge_color = "var(--color-green)"
        elif score >= 50:
            gauge_color = "var(--color-yellow)"
        else:
            gauge_color = "var(--color-red)"

        # Gauge
        gauge_html = (
            '<div class="gauge-container">\n'
            '  <div class="gauge-track">\n'
            f'    <div class="gauge-fill" style="width:{score:.0f}%;'
            f'background:{gauge_color}"></div>\n'
            "  </div>\n"
            f'  <div class="gauge-label">{score:.0f}/100 &mdash; {html.escape(status)}</div>\n'
            "</div>"
        )

        # Component breakdown
        comp_html = ""
        for comp_name, comp_score in efficiency_report.component_scores.items():
            pct = min(comp_score, 100)
            color = (
                "var(--color-green)" if comp_score >= 70
                else "var(--color-yellow)" if comp_score >= 50
                else "var(--color-red)"
            )
            display_name = comp_name.replace("_", " ").title()
            comp_html += (
                f'<div class="bar-row">\n'
                f'  <span class="bar-label">{html.escape(display_name)}</span>\n'
                f'  <div class="bar-track">\n'
                f'    <div class="bar-fill" style="width:{pct:.0f}%;'
                f'background:{color}"></div>\n'
                f'  </div>\n'
                f'  <span class="bar-value">{comp_score:.0f}</span>\n'
                f'</div>\n'
            )

        return (
            '<div class="section">\n'
            "  <h2>Power Efficiency Score</h2>\n"
            f"  {gauge_html}\n"
            "  <h3>Component Scores</h3>\n"
            f'  <div class="bar-chart">{comp_html}</div>\n'
            "</div>"
        )

    @staticmethod
    def _render_recommendations_section(
        recommendations: List[Recommendation],
    ) -> str:
        """Render prioritized recommendation cards."""
        if not recommendations:
            return (
                '<div class="section">\n'
                "  <h2>Recommendations</h2>\n"
                "  <p>No recommendations at this time.</p>\n"
                "</div>"
            )

        cards_html = ""
        for rec in recommendations:
            severity_class = rec.severity.value.lower()
            impact = (
                f"+{rec.estimated_impact_minutes:.0f} min"
                if rec.estimated_impact_minutes > 0
                else ""
            )
            cards_html += (
                f'<div class="rec-card rec-{severity_class}">\n'
                f'  <div class="rec-header">\n'
                f'    <span class="rec-severity">{html.escape(rec.severity.value)}</span>\n'
                f'    <span class="rec-category">{html.escape(rec.category.value)}</span>\n'
                f"  </div>\n"
                f'  <div class="rec-body">{html.escape(rec.description)}</div>\n'
                f'  <div class="rec-footer">\n'
                f'    <span class="rec-action">{html.escape(rec.action)}</span>\n'
                f'    <span class="rec-impact">{impact}</span>\n'
                f"  </div>\n"
                f"</div>\n"
            )

        return (
            '<div class="section">\n'
            "  <h2>Recommendations</h2>\n"
            f'  <div class="rec-grid">{cards_html}</div>\n'
            "</div>"
        )

    @staticmethod
    def _render_process_table(
        processes: List[Dict[str, Any]],
    ) -> str:
        """Render a table of power-hungry processes.

        Args:
            processes: List of dicts with keys ``name``, ``pid``,
                ``cpu_percent``, ``power_impact``.
        """
        rows_html = ""
        for proc in processes[:20]:
            name = html.escape(str(proc.get("name", "?")))
            pid = proc.get("pid", "?")
            cpu = proc.get("cpu_percent", 0)
            impact = proc.get("power_impact", 0)
            rows_html += (
                f"<tr>\n"
                f"  <td>{pid}</td>\n"
                f"  <td>{name}</td>\n"
                f"  <td>{cpu:.1f}%</td>\n"
                f"  <td>{impact:.1f}</td>\n"
                f"</tr>\n"
            )

        return (
            '<div class="section">\n'
            "  <h2>Power-Hungry Processes</h2>\n"
            "  <table>\n"
            "    <thead><tr>\n"
            "      <th>PID</th><th>Name</th>"
            "<th>CPU %</th><th>Power Impact</th>\n"
            "    </tr></thead>\n"
            f"    <tbody>{rows_html}</tbody>\n"
            "  </table>\n"
            "</div>"
        )

    @staticmethod
    def _render_footer() -> str:
        """Render the report footer."""
        return (
            '<div class="footer">\n'
            "  Power Battery Optimizer v1.0.0\n"
            "</div>"
        )

    # ------------------------------------------------------------------ #
    #  HTML wrapper                                                        #
    # ------------------------------------------------------------------ #

    @staticmethod
    def _wrap_html(body: str, timestamp: str) -> str:
        """Wrap section HTML in a full HTML document with embedded CSS."""
        return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Power &amp; Battery Analysis Report</title>
<style>
  :root {{
    --color-green: #43a047;
    --color-yellow: #f9a825;
    --color-red: #e53935;
    --color-primary: #1565c0;
  }}
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{
    font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
    background: #f0f2f5; color: #333; line-height: 1.6; padding: 20px;
  }}
  .container {{ max-width: 960px; margin: 0 auto; }}
  .header {{
    background: linear-gradient(135deg, #1565c0, #0d47a1);
    color: #fff; padding: 30px; border-radius: 8px 8px 0 0;
    text-align: center;
  }}
  .header h1 {{ font-size: 22px; }}
  .header .subtitle {{ opacity: 0.85; font-size: 14px; margin-top: 4px; }}
  .section {{
    background: #fff; padding: 24px 28px;
    border-bottom: 1px solid #e0e0e0;
  }}
  .section:last-of-type {{ border-bottom: none; border-radius: 0 0 8px 8px; }}
  .section h2 {{
    color: var(--color-primary); font-size: 18px;
    margin-bottom: 14px; border-bottom: 2px solid #e3f2fd;
    padding-bottom: 6px;
  }}
  .section h3 {{ font-size: 15px; margin: 16px 0 8px; color: #555; }}
  .metric-grid {{
    display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
    gap: 12px; margin-bottom: 16px;
  }}
  .metric-card {{
    background: #f8f9fa; border-radius: 6px; padding: 14px;
    border-left: 4px solid var(--color-primary);
  }}
  .metric-card .label {{ font-size: 11px; color: #888; text-transform: uppercase; }}
  .metric-card .value {{ font-size: 20px; font-weight: bold; color: var(--color-primary); }}
  /* Bar charts */
  .bar-chart {{ margin: 8px 0; }}
  .bar-row {{ display: flex; align-items: center; margin: 4px 0; }}
  .bar-label {{ width: 110px; font-size: 13px; color: #555; flex-shrink: 0; }}
  .bar-track {{
    flex: 1; background: #e0e0e0; height: 18px;
    border-radius: 9px; overflow: hidden; margin: 0 10px;
  }}
  .bar-fill {{ height: 100%; border-radius: 9px; transition: width 0.3s; }}
  .bar-value {{ width: 70px; text-align: right; font-size: 13px; font-weight: 600; }}
  /* Gauge */
  .gauge-container {{ text-align: center; margin: 16px 0; }}
  .gauge-track {{
    width: 100%; background: #e0e0e0; height: 28px;
    border-radius: 14px; overflow: hidden;
  }}
  .gauge-fill {{ height: 100%; border-radius: 14px; transition: width 0.4s; }}
  .gauge-label {{ margin-top: 8px; font-size: 18px; font-weight: bold; }}
  /* Recommendation cards */
  .rec-grid {{ display: flex; flex-direction: column; gap: 10px; }}
  .rec-card {{
    border-radius: 6px; padding: 14px; border-left: 5px solid #ccc;
    background: #fafafa;
  }}
  .rec-high {{ border-left-color: var(--color-red); background: #fff5f5; }}
  .rec-medium {{ border-left-color: var(--color-yellow); background: #fffde7; }}
  .rec-low {{ border-left-color: var(--color-green); background: #f1f8e9; }}
  .rec-header {{ display: flex; justify-content: space-between; margin-bottom: 6px; }}
  .rec-severity {{ font-weight: bold; font-size: 12px; text-transform: uppercase; }}
  .rec-category {{ font-size: 11px; color: #888; text-transform: uppercase; }}
  .rec-body {{ font-size: 14px; margin-bottom: 8px; }}
  .rec-footer {{ display: flex; justify-content: space-between; font-size: 12px; color: #666; }}
  .rec-action {{ font-style: italic; }}
  .rec-impact {{ font-weight: bold; color: var(--color-green); }}
  /* Anomaly box */
  .anomaly-box {{
    background: #fff3e0; border-left: 4px solid #ff9800;
    padding: 10px 14px; margin-top: 12px; border-radius: 0 4px 4px 0;
  }}
  .anomaly-box ul {{ margin: 6px 0 0 20px; }}
  /* Table */
  table {{ width: 100%; border-collapse: collapse; font-size: 14px; margin-top: 10px; }}
  th {{
    background: #e3f2fd; color: var(--color-primary);
    padding: 10px 12px; text-align: left; font-weight: 600;
  }}
  td {{ padding: 8px 12px; border-bottom: 1px solid #eee; }}
  tr:hover td {{ background: #f5f5f5; }}
  .footer {{
    text-align: center; padding: 14px; color: #aaa; font-size: 12px;
    background: #fff; border-radius: 0 0 8px 8px;
  }}
  .timestamp {{
    text-align: center; font-size: 12px; color: #aaa;
    padding: 8px; background: #fff;
  }}
</style>
</head>
<body>
<div class="container">
{body}
<div class="timestamp">Generated: {timestamp}</div>
</div>
</body>
</html>"""
