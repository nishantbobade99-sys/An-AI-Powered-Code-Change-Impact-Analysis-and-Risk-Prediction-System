from __future__ import annotations

from app.impact.change_detector import (
    ChangeDetectionResult,
    ChangedFileDelta,
    ChangedSymbolDelta,
    detect_changes_from_unified_diff,
)
from app.impact.impact_analyzer import ImpactedItem
from app.risk.risk_engine import calculate_risk_assessment


def test_unified_diff_detection_maps_to_symbols():
    diff = """--- a/app/services/payment.py
+++ b/app/services/payment.py
@@ -10,2 +10,3 @@
 def process_payment(order_id: int):
+    validate_order(order_id)
     return True
"""
    symbols = [
        {
            "symbol_uid": "app/services/payment.py::function::process_payment",
            "qualified_name": "process_payment",
            "symbol_type": "function",
            "file_path": "app/services/payment.py",
            "start_line": 10,
            "end_line": 14,
            "signature": "def process_payment(order_id: int)",
        }
    ]
    res = detect_changes_from_unified_diff(diff, symbols)
    assert res.summary["total_changed_files"] == 1
    assert res.changed_files[0].lines_added == 1
    assert any(s.symbol_name == "process_payment" for s in res.changed_symbols)


def test_deterministic_risk_assessment_bounds_and_factors():
    change = ChangeDetectionResult(
        changed_files=[ChangedFileDelta(file_path="a.py", change_type="modified", lines_added=40, lines_deleted=10)],
        changed_symbols=[ChangedSymbolDelta(file_path="a.py", symbol_uid="a.py::function::f", symbol_name="f", symbol_type="function", change_type="modified", lines_added=40, lines_deleted=10)],
        api_changes=[{"file": "api.py", "endpoint": "POST /pay", "change": "modified"}],
    )
    impacted = [
        ImpactedItem(
            symbol_id=None,
            symbol_uid="api.py::api_endpoint::POST /pay",
            component_name="POST /pay",
            file_path="api.py",
            component_type="api_endpoint",
            impact_level="direct",
            impact_category="api_impact",
            distance=1,
            direction="upstream_caller",
            relationship_type="CALLS",
            dependency_path=["a.py::function::f", "api.py::api_endpoint::POST /pay"],
            criticality="critical",
            confidence="confirmed",
            evidence="calls",
            explanation="Potentially affected",
        )
    ]
    ra = calculate_risk_assessment(change, impacted, mapped_test_count=0, prior_high_risk_count=1)
    assert 0 <= ra.overall_score <= 100
    assert ra.risk_category in ("low", "medium", "high", "critical")
    assert len(ra.factors) == 5
    assert abs(sum(f.weight for f in ra.factors) - 1.0) < 0.01
    assert "measured_facts" in ra.facts_vs_heuristics
