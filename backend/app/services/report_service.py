from __future__ import annotations

import csv
import io
import json
from typing import Any, Dict

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def export_report_json(report_payload: Dict[str, Any]) -> bytes:
    return json.dumps(report_payload, indent=2, default=str).encode("utf-8")


def export_report_csv(report_payload: Dict[str, Any]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    data = report_payload.get("report_data", {})

    writer.writerow(["Report Title", report_payload.get("title", "")])
    writer.writerow(["Report Type", report_payload.get("report_type", "")])
    writer.writerow(["Generated At", report_payload.get("created_at", "")])
    writer.writerow([])

    if "risk_assessment" in data and data["risk_assessment"]:
        ra = data["risk_assessment"]
        writer.writerow(["Risk Score", ra.get("overall_score")])
        writer.writerow(["Risk Category", ra.get("risk_category")])
        writer.writerow([])

    impacted = data.get("impacted_components", [])
    if impacted:
        writer.writerow(
            ["Component", "File Path", "Type", "Impact Level", "Category", "Distance", "Direction", "Criticality", "Evidence"]
        )
        for item in impacted:
            writer.writerow(
                [
                    item.get("component_name", ""),
                    item.get("file_path", ""),
                    item.get("component_type", ""),
                    item.get("impact_level", ""),
                    item.get("impact_category", ""),
                    item.get("distance", ""),
                    item.get("direction", ""),
                    item.get("criticality", ""),
                    item.get("evidence", ""),
                ]
            )
        writer.writerow([])

    tests = data.get("test_recommendations", [])
    if tests:
        writer.writerow(["Recommended Test", "File Path", "Framework", "Priority", "Mapping Type", "Reason"])
        for t in tests:
            writer.writerow(
                [
                    t.get("test_name", ""),
                    t.get("test_file_path", ""),
                    t.get("framework", ""),
                    t.get("priority", ""),
                    t.get("mapping_type", ""),
                    t.get("reason", ""),
                ]
            )

    if not impacted and not tests:
        inventory = data.get("inventory", {})
        writer.writerow(["Metric", "Value"])
        for k in ("total_files", "analyzed_files", "functions_count", "classes_count", "api_endpoints_count", "dependency_edges_count", "test_cases_count"):
            if k in inventory:
                writer.writerow([k, inventory[k]])

    return buf.getvalue().encode("utf-8")


def export_report_pdf(report_payload: Dict[str, Any]) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter, title=report_payload.get("title", "ImpactIQ Report"))
    styles = getSampleStyleSheet()
    story = []

    story.append(Paragraph("ImpactIQ Engineering Analysis Report", styles["Title"]))
    story.append(Paragraph(str(report_payload.get("title", "")), styles["Heading2"]))
    story.append(
        Paragraph(
            f"Type: {report_payload.get('report_type')} | Date: {report_payload.get('created_at')}",
            styles["Normal"],
        )
    )
    story.append(Spacer(1, 12))

    data = report_payload.get("report_data", {})
    if data.get("risk_assessment"):
        ra = data["risk_assessment"]
        story.append(Paragraph("Risk Assessment", styles["Heading3"]))
        story.append(
            Paragraph(
                f"Overall Risk Score: <b>{ra.get('overall_score')}/100</b> ({str(ra.get('risk_category')).upper()})",
                styles["Normal"],
            )
        )
        story.append(Paragraph(str(ra.get("summary", "")), styles["Normal"]))
        story.append(Spacer(1, 10))

    changed_files = data.get("changed_files", [])
    if changed_files:
        story.append(Paragraph("Changed Files", styles["Heading3"]))
        rows = [["File Path", "Change", "+Lines", "-Lines"]]
        for cf in changed_files[:25]:
            rows.append(
                [
                    str(cf.get("file_path", ""))[:55],
                    str(cf.get("change_type", "")),
                    str(cf.get("lines_added", 0)),
                    str(cf.get("lines_deleted", 0)),
                ]
            )
        tbl = Table(rows, colWidths=[270, 80, 60, 60])
        tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                ]
            )
        )
        story.append(tbl)
        story.append(Spacer(1, 10))

    impacted = data.get("impacted_components", [])
    if impacted:
        story.append(Paragraph("Impacted Components", styles["Heading3"]))
        rows = [["Component", "Level", "Dist", "Criticality"]]
        for imp in impacted[:30]:
            rows.append(
                [
                    str(imp.get("component_name", ""))[:48],
                    str(imp.get("impact_level", "")),
                    str(imp.get("distance", "")),
                    str(imp.get("criticality", "")),
                ]
            )
        tbl = Table(rows, colWidths=[270, 75, 45, 80])
        tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                ]
            )
        )
        story.append(tbl)
        story.append(Spacer(1, 10))

    tests = data.get("test_recommendations", [])
    if tests:
        story.append(Paragraph("Recommended Tests", styles["Heading3"]))
        for t in tests[:20]:
            story.append(
                Paragraph(
                    f"• [{str(t.get('priority', '')).upper()}] {t.get('test_name')} ({t.get('test_file_path')}) — {t.get('reason')}",
                    styles["Normal"],
                )
            )
        story.append(Spacer(1, 10))

    limitations = report_payload.get("limitations", [])
    if limitations:
        story.append(Paragraph("Analysis Limitations", styles["Heading3"]))
        for lim in limitations:
            story.append(Paragraph(f"• {lim}", styles["Normal"]))

    doc.build(story)
    return buf.getvalue()
