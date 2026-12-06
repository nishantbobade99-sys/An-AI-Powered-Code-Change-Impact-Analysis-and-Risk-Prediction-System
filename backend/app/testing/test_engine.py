from __future__ import annotations

import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from app.core.config import get_settings
from app.impact.change_detector import ChangedSymbolDelta
from app.impact.impact_analyzer import ImpactedItem
from app.models.code import DependencyEdge, ProjectSymbol
from app.models.testing import TestCase, TestFile

settings = get_settings()


@dataclass
class RecommendedTestItem:
    test_case_id: Optional[str]
    test_file_path: str
    test_name: str
    framework: str
    priority: str  # critical | high | medium | low
    rank_score: float
    mapping_type: str  # confirmed | inferred | ai_suggestion
    reason: str
    related_components: List[str]
    expected_purpose: str
    is_ai_suggested: bool = False
    suggested_scenario: Optional[Dict] = None


def infer_test_framework(file_path: str, file_content: str = "") -> str:
    lower_path = file_path.lower()
    lower_txt = file_content.lower()
    if lower_path.endswith(".py"):
        if "unittest" in lower_txt and "testcase" in lower_txt:
            return "unittest"
        return "pytest"
    if lower_path.endswith((".ts", ".tsx", ".js", ".jsx")):
        if "vitest" in lower_txt:
            return "vitest"
        return "jest"
    if lower_path.endswith(".java"):
        return "junit"
    return "unknown"


def recommend_tests_for_change(
    changed_files: List[str],
    changed_symbols: List[ChangedSymbolDelta],
    impacted_items: List[ImpactedItem],
    test_files: List[TestFile],
    test_cases: List[TestCase],
    edges: List[DependencyEdge],
    symbols_by_id: Dict[str, ProjectSymbol],
) -> Tuple[List[RecommendedTestItem], List[Dict]]:
    """
    Rank existing tests by confirmed/inferred graph distance to changed & impacted components,
    plus report coverage gaps and AI-labeled test scenario suggestions.
    """
    changed_file_set = set(changed_files)
    changed_sym_uids = {c.symbol_uid for c in changed_symbols}
    impacted_by_uid = {i.symbol_uid: i for i in impacted_items}

    # Build mapping: test_symbol_id -> list of (target_uid, confidence, evidence)
    test_edges_by_src: Dict[str, List[Tuple[str, str, str]]] = {}
    for edge in edges:
        if edge.edge_type in ("TESTS", "CALLS", "IMPORTS", "USES"):
            tgt = symbols_by_id.get(edge.target_symbol_id)
            if tgt:
                test_edges_by_src.setdefault(edge.source_symbol_id, []).append(
                    (tgt.symbol_uid, edge.confidence, edge.evidence or "")
                )

    tf_by_id = {tf.id: tf for tf in test_files}
    recommendations: List[RecommendedTestItem] = []
    covered_uids: Set[str] = set()

    # 1. Evaluate discovered TestCase rows
    for tc in test_cases:
        tf = tf_by_id.get(tc.test_file_id)
        fw = tf.framework if tf else "unknown"
        fpath = tf.file_path if tf else ""

        score = 0.0
        reasons: List[str] = []
        related: List[str] = []
        mapping_type = "inferred"

        # Direct test file modified
        if fpath in changed_file_set:
            score += 75.0
            mapping_type = "confirmed"
            reasons.append("Test file itself was modified.")

        # Graph edges from this test case or its file
        candidate_links: List[Tuple[str, str, str]] = []
        if tc.symbol_id and tc.symbol_id in test_edges_by_src:
            candidate_links.extend(test_edges_by_src[tc.symbol_id])
        if tf and tf.file_id and tf.file_id in test_edges_by_src:
            candidate_links.extend(test_edges_by_src[tf.file_id])

        for tgt_uid, conf, _ev in candidate_links:
            tgt_file = tgt_uid.split("::")[0]
            if tgt_uid in changed_sym_uids or tgt_file in changed_file_set:
                score += 95.0 if conf == "confirmed" else 70.0
                if conf == "confirmed":
                    mapping_type = "confirmed"
                related.append(tgt_uid.split("::")[-1])
                covered_uids.add(tgt_uid)
                reasons.append(f"Directly covers changed component {tgt_uid.split('::')[-1]}.")
            elif tgt_uid in impacted_by_uid:
                imp = impacted_by_uid[tgt_uid]
                dist_bonus = max(20.0, 65.0 - (imp.distance - 1) * 15.0)
                score += dist_bonus
                if conf == "confirmed":
                    mapping_type = "confirmed"
                related.append(imp.component_name)
                covered_uids.add(tgt_uid)
                reasons.append(
                    f"Covers impacted component {imp.component_name} (distance {imp.distance})."
                )

        # Naming heuristic fallback if no graph link hit
        if score == 0.0:
            test_stem = Path(fpath).stem.lower().replace("test_", "").replace("_test", "").replace(".test", "").replace(".spec", "")
            for cf in changed_files:
                cf_stem = Path(cf).stem.lower()
                if test_stem and (test_stem == cf_stem or test_stem in cf_stem or cf_stem in test_stem):
                    score += 45.0
                    mapping_type = "inferred"
                    related.append(cf)
                    covered_uids.add(f"{cf}::file::{cf}")
                    reasons.append(f"Filename convention matches changed module '{cf}'.")

        if score > 0:
            priority = (
                "critical"
                if score >= 90
                else ("high" if score >= 65 else ("medium" if score >= 40 else "low"))
            )
            recommendations.append(
                RecommendedTestItem(
                    test_case_id=tc.id,
                    test_file_path=fpath,
                    test_name=tc.qualified_name,
                    framework=fw,
                    priority=priority,
                    rank_score=round(min(100.0, score), 2),
                    mapping_type=mapping_type,
                    reason=" ".join(dict.fromkeys(reasons)),
                    related_components=sorted(set(related)),
                    expected_purpose=f"Validate behavior and prevent regression in {', '.join(sorted(set(related))[:3]) or fpath}.",
                )
            )

    # Deduplicate and sort
    recommendations.sort(key=lambda r: (-r.rank_score, r.test_file_path, r.test_name))

    # 2. Identify Coverage Gaps
    coverage_gaps: List[Dict] = []
    for cs in changed_symbols:
        if cs.symbol_type == "test_case":
            continue
        file_uid = f"{cs.file_path}::file::{cs.file_path}"
        if cs.symbol_uid not in covered_uids and file_uid not in covered_uids:
            coverage_gaps.append(
                {
                    "symbol_uid": cs.symbol_uid,
                    "component_name": cs.symbol_name,
                    "file_path": cs.file_path,
                    "component_type": cs.symbol_type,
                    "reason": "Changed component has no statically mapped existing test cases.",
                }
            )
    for imp in impacted_items:
        if imp.component_type == "test_case":
            continue
        if imp.symbol_uid not in covered_uids and imp.criticality in ("high", "critical"):
            coverage_gaps.append(
                {
                    "symbol_uid": imp.symbol_uid,
                    "component_name": imp.component_name,
                    "file_path": imp.file_path,
                    "component_type": imp.component_type,
                    "reason": f"High-criticality impacted component ({imp.impact_level}) lacks mapped tests.",
                }
            )

    return recommendations, coverage_gaps[:25]


def execute_tests_isolated(
    workspace_path: Optional[Path],
    recommendations: List[RecommendedTestItem],
) -> List[Dict]:
    """
    Isolated test execution using disposable Docker container with strict limits:
    --network=none, --read-only, memory/cpu/pids caps.
    If disabled via config or Docker unavailable, honestly reports 'not_executed'.
    """
    if not settings.ALLOW_SANDBOX_TEST_EXECUTION:
        return [
            {
                "recommendation": r.test_name,
                "test_file_path": r.test_file_path,
                "status": "not_executed",
                "exit_code": None,
                "duration_ms": 0,
                "stdout": "",
                "stderr": "Isolated sandbox test execution is disabled (ALLOW_SANDBOX_TEST_EXECUTION=false).",
                "sandbox_mode": "disabled",
            }
            for r in recommendations[:10]
        ]

    docker_bin = shutil.which("docker")
    if not docker_bin or not workspace_path or not workspace_path.exists():
        return [
            {
                "recommendation": r.test_name,
                "test_file_path": r.test_file_path,
                "status": "not_executed",
                "exit_code": None,
                "duration_ms": 0,
                "stdout": "",
                "stderr": "Isolated Docker sandbox unavailable in current runtime environment.",
                "sandbox_mode": "unavailable",
            }
            for r in recommendations[:10]
        ]

    results: List[Dict] = []
    py_files = sorted({r.test_file_path for r in recommendations if r.framework in ("pytest", "unittest")})[:5]
    if not py_files:
        return [
            {
                "recommendation": "N/A",
                "test_file_path": "",
                "status": "not_executed",
                "exit_code": None,
                "duration_ms": 0,
                "stdout": "",
                "stderr": "No Python test targets eligible for configured Python sandbox image.",
                "sandbox_mode": "docker_isolated",
            }
        ]

    start = time.monotonic()
    cmd = [
        docker_bin,
        "run",
        "--rm",
        "--network=none",
        "--read-only",
        "--memory=256m",
        "--cpus=0.5",
        "--pids-limit=64",
        "-v",
        f"{workspace_path.resolve()}:/repo:ro",
        "-w",
        "/repo",
        settings.TEST_SANDBOX_IMAGE,
        "python",
        "-m",
        "pytest",
        *py_files,
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=settings.TEST_EXECUTION_TIMEOUT_SECONDS,
        )
        duration = int((time.monotonic() - start) * 1000)
        status = "passed" if proc.returncode == 0 else "failed"
        results.append(
            {
                "recommendation": ", ".join(py_files),
                "test_file_path": py_files[0],
                "status": status,
                "exit_code": proc.returncode,
                "duration_ms": duration,
                "stdout": proc.stdout[-4000:],
                "stderr": proc.stderr[-2000:],
                "sandbox_mode": "docker_isolated",
            }
        )
    except Exception as exc:
        duration = int((time.monotonic() - start) * 1000)
        results.append(
            {
                "recommendation": ", ".join(py_files),
                "test_file_path": py_files[0],
                "status": "error",
                "exit_code": -1,
                "duration_ms": duration,
                "stdout": "",
                "stderr": f"Sandbox execution failed: {exc}",
                "sandbox_mode": "docker_isolated",
            }
        )
    return results
