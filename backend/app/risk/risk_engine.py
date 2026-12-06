from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from app.core.config import get_settings
from app.impact.change_detector import ChangeDetectionResult
from app.impact.impact_analyzer import ImpactedItem

settings = get_settings()


@dataclass
class ComputedRiskFactor:
    factor_key: str
    factor_name: str
    raw_value: float
    normalized_score: float
    weight: float
    weighted_contribution: float
    basis: str  # measured_fact | heuristic_estimate
    explanation: str


@dataclass
class ComputedRiskAssessment:
    overall_score: float
    risk_category: str  # low | medium | high | critical
    thresholds: Dict[str, int]
    weights: Dict[str, float]
    summary: str
    recommended_actions: List[str]
    model_type: str
    facts_vs_heuristics: Dict[str, Any]
    factors: List[ComputedRiskFactor]


class RiskPredictorInterface:
    """Extension point for future ML-backed risk classifiers/regressors."""

    def is_ready(self) -> bool:
        return False

    def predict(self, features: Dict[str, float]) -> Optional[Dict[str, Any]]:
        return None


class MLRiskPredictorPlaceholder(RiskPredictorInterface):
    """
    Placeholder extension point for ML-based risk prediction.
    Remains inactive until labeled historical regression training data and
    documented evaluation metrics are available.
    """

    def is_ready(self) -> bool:
        return False

    def status_note(self) -> str:
        return (
            "ML risk model is disabled (insufficient labeled regression training history). "
            "Using transparent deterministic baseline v1."
        )


def calculate_risk_assessment(
    change_result: ChangeDetectionResult,
    impacted_items: List[ImpactedItem],
    mapped_test_count: int,
    prior_high_risk_count: int = 0,
    weights_override: Optional[Dict[str, float]] = None,
    thresholds_override: Optional[Dict[str, int]] = None,
) -> ComputedRiskAssessment:
    """
    Deterministic, explainable baseline risk scoring model (0–100).
    Avoids double-counting correlated signals by separating orthogonal dimensions:
    1. Dependency Impact (blast radius & max propagation depth)
    2. Component Criticality (API endpoints, DB models, high-centrality nodes)
    3. Change Complexity (lines touched, symbols changed, contract changes)
    4. Test Coverage Deficit (fraction of impacted non-test components lacking test mapping)
    5. Historical Risk (observed prior high-risk changes on this project)
    """
    weights = weights_override or {
        "dependency_impact": settings.RISK_WEIGHT_DEPENDENCY_IMPACT,
        "component_criticality": settings.RISK_WEIGHT_CRITICALITY,
        "change_complexity": settings.RISK_WEIGHT_CHANGE_COMPLEXITY,
        "test_deficit": settings.RISK_WEIGHT_TEST_DEFICIT,
        "historical_risk": settings.RISK_WEIGHT_HISTORICAL,
    }
    # Normalize weights to sum to 1.0
    total_w = sum(weights.values()) or 1.0
    weights = {k: round(v / total_w, 4) for k, v in weights.items()}

    thresholds = thresholds_override or {
        "medium": settings.RISK_THRESHOLD_MEDIUM,
        "high": settings.RISK_THRESHOLD_HIGH,
        "critical": settings.RISK_THRESHOLD_CRITICAL,
    }

    non_test_impacted = [i for i in impacted_items if i.component_type != "test_case"]
    impacted_count = len(non_test_impacted)
    max_depth = max((i.distance for i in non_test_impacted), default=0)

    # 1. Dependency Impact (0-100): combines breadth (70%) + depth (30%)
    breadth_score = min(100.0, (impacted_count / 15.0) * 100.0)
    depth_score = min(100.0, (max_depth / 4.0) * 100.0)
    dep_norm = round(0.7 * breadth_score + 0.3 * depth_score, 2)

    # 2. Component Criticality (0-100)
    critical_nodes = sum(1 for i in non_test_impacted if i.criticality == "critical")
    high_nodes = sum(1 for i in non_test_impacted if i.criticality == "high")
    api_changes = len(change_result.api_changes)
    db_changes = len(change_result.db_schema_changes)
    crit_raw = critical_nodes * 25 + high_nodes * 12 + api_changes * 20 + db_changes * 25
    crit_norm = round(min(100.0, float(crit_raw)), 2)

    # 3. Change Complexity (0-100)
    lines_changed = sum(f.lines_added + f.lines_deleted for f in change_result.changed_files)
    syms_changed = len(change_result.changed_symbols)
    comp_norm = round(min(100.0, (lines_changed / 300.0) * 65.0 + (syms_changed / 12.0) * 35.0), 2)

    # 4. Test Coverage Deficit (0-100)
    if impacted_count == 0 and syms_changed == 0:
        deficit_norm = 0.0
    elif mapped_test_count == 0:
        deficit_norm = 85.0
    else:
        target_ratio = mapped_test_count / max(impacted_count + syms_changed, 1)
        deficit_norm = round(max(0.0, min(100.0, (1.0 - min(target_ratio, 1.0)) * 100.0)), 2)

    # 5. Historical Risk (0-100)
    hist_norm = round(min(100.0, prior_high_risk_count * 25.0), 2)

    factors = [
        ComputedRiskFactor(
            factor_key="dependency_impact",
            factor_name="Dependency Blast Radius & Depth",
            raw_value=float(impacted_count),
            normalized_score=dep_norm,
            weight=weights["dependency_impact"],
            weighted_contribution=round(dep_norm * weights["dependency_impact"], 2),
            basis="measured_fact",
            explanation=f"{impacted_count} downstream/upstream non-test components impacted up to graph distance {max_depth}.",
        ),
        ComputedRiskFactor(
            factor_key="component_criticality",
            factor_name="Affected Component & Contract Criticality",
            raw_value=float(critical_nodes + high_nodes + api_changes + db_changes),
            normalized_score=crit_norm,
            weight=weights["component_criticality"],
            weighted_contribution=round(crit_norm * weights["component_criticality"], 2),
            basis="heuristic_estimate",
            explanation=(
                f"{critical_nodes} critical and {high_nodes} high-centrality components impacted; "
                f"{api_changes} API and {db_changes} DB model changes detected."
            ),
        ),
        ComputedRiskFactor(
            factor_key="change_complexity",
            factor_name="Change Size & Symbol Churn",
            raw_value=float(lines_changed),
            normalized_score=comp_norm,
            weight=weights["change_complexity"],
            weighted_contribution=round(comp_norm * weights["change_complexity"], 2),
            basis="measured_fact",
            explanation=f"{lines_changed} lines changed across {len(change_result.changed_files)} files and {syms_changed} symbols.",
        ),
        ComputedRiskFactor(
            factor_key="test_deficit",
            factor_name="Test Mapping Deficit",
            raw_value=float(mapped_test_count),
            normalized_score=deficit_norm,
            weight=weights["test_deficit"],
            weighted_contribution=round(deficit_norm * weights["test_deficit"], 2),
            basis="heuristic_estimate",
            explanation=f"{mapped_test_count} existing test cases statically mapped to changed/impacted components.",
        ),
        ComputedRiskFactor(
            factor_key="historical_risk",
            factor_name="Historical Failure / High-Risk Frequency",
            raw_value=float(prior_high_risk_count),
            normalized_score=hist_norm,
            weight=weights["historical_risk"],
            weighted_contribution=round(hist_norm * weights["historical_risk"], 2),
            basis="measured_fact",
            explanation=(
                f"{prior_high_risk_count} prior high-risk analyses recorded for this project."
                if prior_high_risk_count > 0
                else "No prior high-risk history recorded for this project (baseline 0)."
            ),
        ),
    ]

    overall = round(min(100.0, sum(f.weighted_contribution for f in factors)), 2)

    if overall >= thresholds["critical"]:
        category = "critical"
    elif overall >= thresholds["high"]:
        category = "high"
    elif overall >= thresholds["medium"]:
        category = "medium"
    else:
        category = "low"

    actions: List[str] = []
    if mapped_test_count > 0:
        actions.append(f"Run the {mapped_test_count} recommended impacted tests before merging.")
    else:
        actions.append("Add targeted unit/integration tests for modified modules before merging.")
    if api_changes > 0:
        actions.append("Verify API contract backwards compatibility and update integration tests.")
    if db_changes > 0:
        actions.append("Review database model/schema changes and validate Alembic/ORM migrations.")
    if critical_nodes > 0:
        actions.append("Perform peer code review focusing on high-centrality dependencies.")
    if not actions:
        actions.append("Perform standard code review and run baseline unit tests.")

    ml_status = MLRiskPredictorPlaceholder().status_note()

    return ComputedRiskAssessment(
        overall_score=overall,
        risk_category=category,
        thresholds=thresholds,
        weights=weights,
        summary=(
            f"Deterministic risk score {overall}/100 ({category.upper()}). "
            f"Driven by {impacted_count} impacted components across {len(change_result.changed_files)} changed files."
        ),
        recommended_actions=actions,
        model_type="deterministic_baseline_v1",
        facts_vs_heuristics={
            "measured_facts": [
                f"{len(change_result.changed_files)} changed files, {lines_changed} lines changed",
                f"{syms_changed} modified/added/deleted symbols",
                f"{impacted_count} statically reachable non-test components (max distance {max_depth})",
                f"{mapped_test_count} statically mapped test cases",
            ],
            "heuristic_estimates": [
                "Component criticality tiers based on graph degree and API/DB role",
                "Weighted normalized aggregation across 5 risk dimensions",
            ],
            "ai_interpretations": [ml_status],
        },
        factors=factors,
    )
