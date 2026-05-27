"""migra.report — generate HTML reconciliation report."""

from __future__ import annotations
import json
from datetime import datetime


def to_html(results: list, output_path: str = "migra_report.html", project: str = "Migration"):
    """
    Generate a client-ready HTML reconciliation report.

    Args:
        results: List of ReconcileReport or ProfileReport objects (or mix).
        output_path: Where to write the HTML file.
        project: Project name shown in the report header.

    Example:
        from migra import reconcile
        from migra.report import to_html

        reports = [
            reconcile("sqlite:///src.db", "sqlite:///tgt.db", "customers", key="id"),
            reconcile("sqlite:///src.db", "sqlite:///tgt.db", "orders", key="order_id"),
        ]
        to_html(reports, "reconciliation_report.html", project="CRM Migration Q2 2026")
    """
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    rows_html = ""
    summary_pass = 0
    summary_fail = 0
    details_html = ""

    for r in results:
        d = r.to_dict()
        table = d.get("table", "unknown")

        # Determine type and status
        if "is_clean" in d:
            # ReconcileReport
            clean = d["is_clean"]
            status_icon = "✅" if clean else "❌"
            status_text = "CLEAN" if clean else "ISSUES"
            if clean:
                summary_pass += 1
            else:
                summary_fail += 1

            rows_html += f"""
            <tr class="{'pass-row' if clean else 'fail-row'}">
                <td><strong>{table}</strong></td>
                <td>Reconcile</td>
                <td>{d['source_count']:,}</td>
                <td>{d['target_count']:,}</td>
                <td>{d['matched_count']:,}</td>
                <td>{d['missing_in_target_count']:,}</td>
                <td>{d['extra_in_target_count']:,}</td>
                <td>{d['value_diff_count']:,}</td>
                <td class="status {'pass' if clean else 'fail'}">{status_icon} {status_text}</td>
            </tr>"""

            # Detail section
            details_html += f"""
            <div class="detail-block {'detail-pass' if clean else 'detail-fail'}">
                <h3>{status_icon} {table}</h3>
                <div class="stats-grid">
                    <div class="stat"><span class="label">Source rows</span><span class="value">{d['source_count']:,}</span></div>
                    <div class="stat"><span class="label">Target rows</span><span class="value">{d['target_count']:,}</span></div>
                    <div class="stat"><span class="label">Matched</span><span class="value">{d['matched_count']:,}</span></div>
                    <div class="stat"><span class="label">Missing</span><span class="value {'red' if d['missing_in_target_count'] else ''}">{d['missing_in_target_count']:,}</span></div>
                    <div class="stat"><span class="label">Extra</span><span class="value {'orange' if d['extra_in_target_count'] else ''}">{d['extra_in_target_count']:,}</span></div>
                    <div class="stat"><span class="label">Value diffs</span><span class="value {'red' if d['value_diff_count'] else ''}">{d['value_diff_count']:,}</span></div>
                </div>"""

            if d.get("schema_issues"):
                details_html += "<h4>Schema Issues</h4><ul>"
                for s in d["schema_issues"]:
                    details_html += f"<li class='issue'>⚠️ {s}</li>"
                details_html += "</ul>"

            if d.get("missing_in_target"):
                details_html += f"<h4>Missing in Target (first 20 of {d['missing_in_target_count']:,})</h4>"
                details_html += "<table class='inner-table'><tr><th>Key Value</th></tr>"
                for k in d["missing_in_target"][:20]:
                    details_html += f"<tr><td>{k}</td></tr>"
                details_html += "</table>"

            if d.get("value_diffs"):
                details_html += f"<h4>Value Differences (first 20 of {d['value_diff_count']:,})</h4>"
                details_html += "<table class='inner-table'><tr><th>Key</th><th>Column</th><th>Source</th><th>Target</th></tr>"
                for diff in d["value_diffs"][:20]:
                    details_html += f"<tr><td>{diff['key']}</td><td>{diff['column']}</td><td class='source-val'>{diff['source']}</td><td class='target-val'>{diff['target']}</td></tr>"
                details_html += "</table>"

            details_html += "</div>"

        else:
            # ProfileReport
            summary_pass += 1
            rows_html += f"""
            <tr class="pass-row">
                <td><strong>{table}</strong></td>
                <td>Profile</td>
                <td>{d['row_count']:,}</td>
                <td>{d['column_count']}</td>
                <td>—</td>
                <td>—</td>
                <td>—</td>
                <td>{d.get('duplicate_key_count', 0):,}</td>
                <td class="status {'fail' if d.get('warnings') else 'pass'}">
                    {'⚠️ WARNINGS' if d.get('warnings') else '✅ CLEAN'}
                </td>
            </tr>"""

    total = summary_pass + summary_fail
    pass_pct = int(100 * summary_pass / total) if total else 0

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Migration Report — {project}</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background: #f4f6f9; color: #1a1a2e; }}
  .header {{ background: linear-gradient(135deg, #1a1a2e, #16213e); color: white; padding: 32px 48px; }}
  .header h1 {{ font-size: 28px; font-weight: 700; }}
  .header p {{ opacity: 0.7; margin-top: 6px; font-size: 14px; }}
  .summary-bar {{ display: flex; gap: 24px; padding: 24px 48px; background: white; border-bottom: 1px solid #e8ecf0; }}
  .summary-card {{ background: #f4f6f9; border-radius: 12px; padding: 16px 24px; min-width: 140px; }}
  .summary-card .num {{ font-size: 32px; font-weight: 700; }}
  .summary-card .lbl {{ font-size: 12px; color: #666; margin-top: 4px; text-transform: uppercase; letter-spacing: 0.5px; }}
  .summary-card.green .num {{ color: #22c55e; }}
  .summary-card.red .num {{ color: #ef4444; }}
  .summary-card.blue .num {{ color: #3b82f6; }}
  .content {{ padding: 32px 48px; }}
  h2 {{ font-size: 18px; font-weight: 600; margin-bottom: 16px; color: #1a1a2e; }}
  table {{ width: 100%; border-collapse: collapse; background: white; border-radius: 12px; overflow: hidden; box-shadow: 0 1px 4px rgba(0,0,0,0.08); margin-bottom: 32px; }}
  th {{ background: #1a1a2e; color: white; padding: 12px 16px; text-align: left; font-size: 12px; text-transform: uppercase; letter-spacing: 0.5px; }}
  td {{ padding: 12px 16px; border-bottom: 1px solid #f0f0f0; font-size: 14px; }}
  .pass-row td {{ background: #f0fdf4; }}
  .fail-row td {{ background: #fef2f2; }}
  .status {{ font-weight: 600; }}
  .pass {{ color: #22c55e; }}
  .fail {{ color: #ef4444; }}
  .detail-block {{ background: white; border-radius: 12px; padding: 24px; margin-bottom: 24px; box-shadow: 0 1px 4px rgba(0,0,0,0.08); }}
  .detail-block h3 {{ font-size: 16px; font-weight: 600; margin-bottom: 16px; }}
  .detail-pass {{ border-left: 4px solid #22c55e; }}
  .detail-fail {{ border-left: 4px solid #ef4444; }}
  .stats-grid {{ display: flex; gap: 16px; flex-wrap: wrap; margin-bottom: 16px; }}
  .stat {{ background: #f4f6f9; border-radius: 8px; padding: 12px 16px; }}
  .stat .label {{ font-size: 11px; color: #888; text-transform: uppercase; }}
  .stat .value {{ font-size: 20px; font-weight: 700; color: #1a1a2e; }}
  .stat .red {{ color: #ef4444; }}
  .stat .orange {{ color: #f97316; }}
  h4 {{ font-size: 14px; color: #444; margin: 16px 0 8px; }}
  .inner-table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  .inner-table th {{ background: #f4f6f9; color: #444; padding: 8px 12px; }}
  .inner-table td {{ padding: 6px 12px; border-bottom: 1px solid #f0f0f0; }}
  .source-val {{ color: #ef4444; }}
  .target-val {{ color: #22c55e; }}
  .issue {{ color: #f97316; margin-left: 16px; margin-bottom: 4px; }}
  .footer {{ text-align: center; color: #aaa; font-size: 12px; padding: 32px; }}
  .progress-bar {{ background: #e8ecf0; border-radius: 99px; height: 8px; margin-top: 8px; }}
  .progress-fill {{ background: {'#22c55e' if pass_pct == 100 else '#f97316' if pass_pct > 70 else '#ef4444'}; height: 8px; border-radius: 99px; width: {pass_pct}%; }}
</style>
</head>
<body>
<div class="header">
  <h1>📊 Migration Reconciliation Report</h1>
  <p>{project} &nbsp;·&nbsp; Generated: {now}</p>
</div>

<div class="summary-bar">
  <div class="summary-card blue"><div class="num">{total}</div><div class="lbl">Tables Checked</div></div>
  <div class="summary-card green"><div class="num">{summary_pass}</div><div class="lbl">Passed</div></div>
  <div class="summary-card red"><div class="num">{summary_fail}</div><div class="lbl">Failed</div></div>
  <div class="summary-card {'green' if pass_pct == 100 else 'red'}">
    <div class="num">{pass_pct}%</div><div class="lbl">Pass Rate</div>
    <div class="progress-bar"><div class="progress-fill"></div></div>
  </div>
</div>

<div class="content">
  <h2>Summary</h2>
  <table>
    <thead>
      <tr>
        <th>Table</th><th>Check Type</th><th>Source Rows</th><th>Target Rows</th>
        <th>Matched</th><th>Missing</th><th>Extra</th><th>Diffs/Dupes</th><th>Status</th>
      </tr>
    </thead>
    <tbody>{rows_html}</tbody>
  </table>

  <h2>Details</h2>
  {details_html}
</div>
<div class="footer">Generated by migra-check &nbsp;·&nbsp; github.com/bhupendra05/migra</div>
</body>
</html>"""

    with open(output_path, "w") as f:
        f.write(html)
    print(f"📄 HTML report saved: {output_path}")
    return output_path
