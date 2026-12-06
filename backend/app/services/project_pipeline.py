from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from app.analyzers.scanner import scan_project_directory
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.security import decrypt_secret
from app.graph.builder import build_dependency_graph
from app.graph.queries import compute_graph_metrics
from app.models.ai_report import AnalysisReport
from app.models.code import (
    DependencyEdge,
    DetectedFramework,
    ProjectFile,
    ProjectLanguage,
    ProjectSymbol,
)
from app.models.project import AnalysisJob, Project, Repository, RepositoryVersion
from app.models.testing import TestCase, TestFile
from app.parsers.base import FileParseResult
from app.parsers.registry import parse_scanned_file
from app.services.github_service import GitHubService
from app.testing.test_engine import infer_test_framework
from app.utils.files import build_directory_tree

settings = get_settings()

ANALYSIS_STAGES = [
    ("Receiving project", 10),
    ("Extracting files", 25),
    ("Scanning project", 42),
    ("Parsing code", 60),
    ("Building dependency graph", 78),
    ("Discovering tests", 90),
    ("Generating project report", 96),
    ("Completed", 100),
]


def _update_job_stage(db: Session, job: AnalysisJob, stage: str, progress: int, status: str = "running") -> bool:
    db.refresh(job)
    if job.cancel_requested:
        job.status = "cancelled"
        job.current_stage = "Cancelled"
        job.completed_at = datetime.now(timezone.utc)
        db.commit()
        return False

    stages = list(job.stages_json or [])
    stages.append(
        {
            "stage": stage,
            "progress": progress,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    )
    job.status = status
    job.current_stage = stage
    job.progress_percent = progress
    job.stages_json = stages
    if status == "completed":
        job.completed_at = datetime.now(timezone.utc)
    db.commit()
    return True


def run_project_analysis_pipeline(job_id: str) -> None:
    """Execute the 8-stage real source-code analysis pipeline for a Project + RepositoryVersion."""
    db = SessionLocal()
    try:
        job = db.query(AnalysisJob).filter(AnalysisJob.id == job_id).first()
        if not job:
            return
        project = db.query(Project).filter(Project.id == job.project_id).first()
        version = db.query(RepositoryVersion).filter(RepositoryVersion.id == job.version_id).first()
        if not project or not version:
            job.status = "failed"
            job.error_message = "Associated project or version record not found."
            db.commit()
            return

        job.started_at = datetime.now(timezone.utc)
        if not _update_job_stage(db, job, "Receiving project", 10):
            return

        # Stage 2: Extract files if GitHub snapshot is not yet downloaded
        if not _update_job_stage(db, job, "Extracting files", 25):
            return

        if version.storage_path and Path(version.storage_path).exists():
            project_root = Path(version.storage_path)
        elif project.source_type == "github":
            repo = db.query(Repository).filter(Repository.project_id == project.id).first()
            if not repo:
                raise RuntimeError("GitHub repository metadata missing.")
            token = decrypt_secret(repo.encrypted_access_token or "") or None
            gh = GitHubService(access_token=token)
            ref = version.commit_sha or version.branch_name or repo.default_branch or "main"
            extracted = gh.download_ref_snapshot(
                owner=repo.owner,
                repo=repo.repo_name,
                ref=ref,
                project_id=project.id,
                version_id=version.id,
                ignored_dirs=project.ignored_dirs_json or settings.DEFAULT_IGNORED_DIRS,
            )
            project_root = extracted.project_root
            version.storage_path = str(project_root)
            version.archive_hash = extracted.archive_hash
            version.total_size_bytes = extracted.total_size_bytes
            db.commit()
        else:
            raise RuntimeError("Snapshot storage directory is missing.")

        # Stage 3: Scanning project
        if not _update_job_stage(db, job, "Scanning project", 42):
            return

        scan_res = scan_project_directory(
            project_root,
            ignored_dirs=project.ignored_dirs_json or settings.DEFAULT_IGNORED_DIRS,
        )

        # Clear any existing records for idempotent retries on this version
        db.query(DependencyEdge).filter(DependencyEdge.version_id == version.id).delete()
        db.query(TestCase).filter(TestCase.version_id == version.id).delete()
        db.query(TestFile).filter(TestFile.version_id == version.id).delete()
        db.query(ProjectSymbol).filter(ProjectSymbol.version_id == version.id).delete()
        db.query(ProjectFile).filter(ProjectFile.version_id == version.id).delete()
        db.query(ProjectLanguage).filter(ProjectLanguage.version_id == version.id).delete()
        db.query(DetectedFramework).filter(DetectedFramework.version_id == version.id).delete()
        db.flush()

        for lang_row in scan_res.languages:
            db.add(
                ProjectLanguage(
                    version_id=version.id,
                    project_id=project.id,
                    language=lang_row["language"],
                    file_count=lang_row["file_count"],
                    line_count=lang_row["line_count"],
                    percentage=lang_row["percentage"],
                    parser_support=lang_row["parser_support"],
                )
            )

        fw_seen = {(f.name.lower(), f.evidence_file) for f in scan_res.frameworks}
        for fw in scan_res.frameworks:
            db.add(
                DetectedFramework(
                    version_id=version.id,
                    project_id=project.id,
                    name=fw.name,
                    category=fw.category,
                    language=fw.language,
                    confidence=fw.confidence,
                    evidence_file=fw.evidence_file,
                )
            )

        # Stage 4: Parsing code
        if not _update_job_stage(db, job, "Parsing code", 60):
            return

        parse_results: List[FileParseResult] = []
        file_orm_by_path: Dict[str, ProjectFile] = {}
        parse_failures = 0

        for scanned in scan_res.files:
            pr = parse_scanned_file(scanned)
            parse_results.append(pr)
            if pr.parse_status in ("error", "partial"):
                parse_failures += 1

            for dfw in pr.detected_frameworks:
                key = (dfw["name"].lower(), dfw["evidence_file"])
                if key not in fw_seen:
                    fw_seen.add(key)
                    db.add(
                        DetectedFramework(
                            version_id=version.id,
                            project_id=project.id,
                            name=dfw["name"],
                            category=dfw["category"],
                            language=dfw["language"],
                            confidence=dfw["confidence"],
                            evidence_file=dfw["evidence_file"],
                        )
                    )

            pf = ProjectFile(
                version_id=version.id,
                project_id=project.id,
                file_path=scanned.rel_path,
                language=scanned.language,
                file_hash=scanned.file_hash,
                size_bytes=scanned.size_bytes,
                line_count=scanned.line_count,
                is_test=scanned.is_test,
                is_config=scanned.is_config,
                is_entry_point=scanned.is_entry_point,
                parse_status=pr.parse_status,
                parse_error=pr.parse_error,
            )
            db.add(pf)
            file_orm_by_path[scanned.rel_path] = pf
        db.flush()

        # Stage 5: Building dependency graph
        if not _update_job_stage(db, job, "Building dependency graph", 78):
            return

        built_graph = build_dependency_graph(parse_results)
        symbol_orm_by_uid: Dict[str, ProjectSymbol] = {}

        for uid, psym in built_graph.symbols_by_uid.items():
            pf = file_orm_by_path.get(psym.file_path)
            sym_row = ProjectSymbol(
                version_id=version.id,
                project_id=project.id,
                file_id=pf.id if pf else None,
                symbol_uid=uid,
                name=psym.name[:200],
                qualified_name=psym.qualified_name[:400],
                symbol_type=psym.symbol_type,
                file_path=psym.file_path,
                signature=psym.signature,
                start_line=psym.start_line,
                end_line=psym.end_line,
                metadata_json=psym.metadata,
            )
            db.add(sym_row)
            symbol_orm_by_uid[uid] = sym_row
        db.flush()

        for edge in built_graph.edges:
            src_sym = symbol_orm_by_uid.get(edge.source_uid)
            tgt_sym = symbol_orm_by_uid.get(edge.target_uid)
            if not src_sym or not tgt_sym:
                continue
            db.add(
                DependencyEdge(
                    version_id=version.id,
                    project_id=project.id,
                    source_symbol_id=src_sym.id,
                    target_symbol_id=tgt_sym.id,
                    edge_type=edge.edge_type,
                    confidence=edge.confidence,
                    evidence=edge.evidence,
                    source_file=edge.source_file,
                    source_line=edge.source_line,
                    metadata_json=edge.metadata,
                )
            )
        db.flush()

        # Stage 6: Discovering tests
        if not _update_job_stage(db, job, "Discovering tests", 90):
            return

        total_test_cases = 0
        test_files_count = 0
        for scanned in scan_res.files:
            if not scanned.is_test:
                continue
            test_files_count += 1
            pf = file_orm_by_path[scanned.rel_path]
            fw = infer_test_framework(scanned.rel_path, scanned.content or "")
            file_test_syms = [
                s
                for s in symbol_orm_by_uid.values()
                if s.file_path == scanned.rel_path and s.symbol_type == "test_case"
            ]
            tf_row = TestFile(
                version_id=version.id,
                project_id=project.id,
                file_id=pf.id,
                file_path=scanned.rel_path,
                framework=fw,
                test_count=len(file_test_syms),
            )
            db.add(tf_row)
            db.flush()
            for ts in file_test_syms:
                total_test_cases += 1
                db.add(
                    TestCase(
                        test_file_id=tf_row.id,
                        version_id=version.id,
                        project_id=project.id,
                        symbol_id=ts.id,
                        name=ts.name,
                        qualified_name=ts.qualified_name,
                        start_line=ts.start_line,
                        end_line=ts.end_line,
                        mapped_targets_json=[],
                    )
                )

        # Stage 7: Generating project report
        if not _update_job_stage(db, job, "Generating project report", 96):
            return

        graph_metrics = compute_graph_metrics(built_graph.nx_graph)
        analyzed_count = sum(1 for pr in parse_results if pr.parse_status in ("parsed", "partial"))
        functions_count = sum(1 for s in symbol_orm_by_uid.values() if s.symbol_type in ("function", "method"))
        classes_count = sum(1 for s in symbol_orm_by_uid.values() if s.symbol_type in ("class", "db_model"))
        api_count = sum(1 for s in symbol_orm_by_uid.values() if s.symbol_type == "api_endpoint")

        warnings = list(scan_res.warnings)
        if parse_failures > 0:
            warnings.append(f"{parse_failures} source file(s) had partial or failed AST parsing.")
        if built_graph.unresolved_imports:
            warnings.append(
                f"{len(built_graph.unresolved_imports)} internal import(s) could not be resolved statically."
            )

        version.file_count = len(scan_res.files) + len(scan_res.skipped_files)
        version.analyzed_file_count = analyzed_count
        version.skipped_file_count = len(scan_res.skipped_files)
        version.total_size_bytes = sum(f.size_bytes for f in scan_res.files)
        version.upload_status = "analyzed"
        version.summary_json = {
            "total_files": len(scan_res.files),
            "analyzed_files": analyzed_count,
            "skipped_files": len(scan_res.skipped_files),
            "functions_count": functions_count,
            "classes_count": classes_count,
            "api_endpoints_count": api_count,
            "dependencies_manifest_count": len(scan_res.dependencies_manifest),
            "dependencies_manifest": scan_res.dependencies_manifest[:100],
            "dependency_edges_count": len(built_graph.edges),
            "test_files_count": test_files_count,
            "test_cases_count": total_test_cases,
            "parse_failures": parse_failures,
            "graph_metrics": {
                "node_count": graph_metrics["node_count"],
                "edge_count": graph_metrics["edge_count"],
                "connected_components": graph_metrics["connected_components"],
                "top_central_nodes": graph_metrics["top_central_nodes"],
            },
            "directory_tree": build_directory_tree([f.rel_path for f in scan_res.files]),
            "warnings": warnings,
        }

        project.latest_version_id = version.id
        project.status = "analyzed"

        db.add(
            AnalysisReport(
                project_id=project.id,
                version_id=version.id,
                user_id=project.user_id,
                title=f"{project.name} — Architecture & Dependency Report ({version.version_label})",
                report_type="project_overview",
                report_data_json={
                    "project_name": project.name,
                    "version_label": version.version_label,
                    "languages": scan_res.languages,
                    "inventory": version.summary_json,
                },
                limitations_json=warnings
                or ["Static analysis reflects syntactically resolvable imports, calls, and inheritance."],
            )
        )

        # Stage 8: Completed
        _update_job_stage(db, job, "Completed", 100, status="completed")

    except Exception as exc:
        db.rollback()
        job = db.query(AnalysisJob).filter(AnalysisJob.id == job_id).first()
        if job:
            job.status = "failed"
            job.error_message = str(exc)[:1000]
            job.completed_at = datetime.now(timezone.utc)
            project = db.query(Project).filter(Project.id == job.project_id).first()
            if project and not project.latest_version_id:
                project.status = "failed"
            db.commit()
    finally:
        db.close()
