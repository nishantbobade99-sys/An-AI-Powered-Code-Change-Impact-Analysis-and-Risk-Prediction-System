from __future__ import annotations

import io
import os
import tempfile
import time
import zipfile
from typing import Dict

import pytest
from fastapi.testclient import TestClient

# Isolate integration test DB in a temporary file before importing app
_TMP_DB = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_TMP_DB.close()
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DB.name}"
os.environ["TASK_RUNNER"] = "local"
os.environ["AI_PROVIDER"] = "disabled"

from app.main import app  # noqa: E402


def _zip_of(files: Dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for k, v in files.items():
            zf.writestr(k, v)
    return buf.getvalue()


PYTHON_V1 = {
    "requirements.txt": "fastapi==0.115.0\nsqlalchemy==2.0.35\npytest==8.3.0\n",
    "app/models/order.py": (
        "class Base:\n    pass\n\n"
        "class Order(Base):\n"
        "    __tablename__ = 'orders'\n"
        "    id: int = 1\n"
    ),
    "app/services/payment_service.py": (
        "from app.models.order import Order\n\n"
        "def process_payment(order_id: int, amount: float) -> dict:\n"
        "    return {'order_id': order_id, 'paid': amount}\n\n"
        "def refund_payment(order_id: int) -> bool:\n"
        "    return True\n"
    ),
    "app/services/invoice_service.py": (
        "from app.services.payment_service import process_payment\n\n"
        "def create_invoice(order_id: int, amount: float) -> dict:\n"
        "    receipt = process_payment(order_id, amount)\n"
        "    return {'invoice': receipt}\n"
    ),
    "app/api/checkout.py": (
        "from fastapi import APIRouter\n"
        "from app.services.invoice_service import create_invoice\n\n"
        "router = APIRouter()\n\n"
        "@router.post('/checkout')\n"
        "def checkout_endpoint(order_id: int, amount: float):\n"
        "    return create_invoice(order_id, amount)\n"
    ),
    "tests/test_payment.py": (
        "from app.services.payment_service import process_payment\n\n"
        "def test_process_payment():\n"
        "    res = process_payment(1, 20.0)\n"
        "    assert res['paid'] == 20.0\n"
    ),
}

PYTHON_V2 = dict(PYTHON_V1)
PYTHON_V2["app/services/payment_service.py"] = (
    "from app.models.order import Order\n\n"
    "def process_payment(order_id: int, amount: float, currency: str = 'USD') -> dict:\n"
    "    if amount <= 0:\n"
    "        raise ValueError('Amount must be positive')\n"
    "    return {'order_id': order_id, 'paid': amount, 'currency': currency}\n\n"
    "def refund_payment(order_id: int) -> bool:\n"
    "    return True\n"
)

REACT_TS_V1 = {
    "package.json": '{"name":"demo-ui","dependencies":{"react":"18.3.1"},"devDependencies":{"vitest":"2.1.0"}}',
    "src/services/authClient.ts": "export function loginUser(email: string) { return { ok: true, email }; }\n",
    "src/hooks/useAuth.ts": "import { loginUser } from '../services/authClient';\nexport function useAuth() { return loginUser('a@b.com'); }\n",
    "src/components/LoginForm.tsx": "import { useAuth } from '../hooks/useAuth';\nexport function LoginForm() { return useAuth(); }\n",
    "src/services/authClient.test.ts": "import { loginUser } from './authClient';\nit('logs in user', () => { loginUser('a@b.com'); });\n",
}

REACT_TS_V2 = dict(REACT_TS_V1)
REACT_TS_V2["src/services/authClient.ts"] = (
    "export function loginUser(email: string, mfaCode?: string) {\n"
    "  return { ok: Boolean(email), email, mfa: Boolean(mfaCode) };\n"
    "}\n"
)

JAVA_V1 = {
    "pom.xml": "<project><dependencies><dependency><artifactId>spring-boot-starter-web</artifactId></dependency></dependencies></project>",
    "src/main/java/com/acme/model/Account.java": "package com.acme.model;\n@Entity\npublic class Account { private Long id; }\n",
    "src/main/java/com/acme/service/BillingService.java": "package com.acme.service;\nimport com.acme.model.Account;\npublic class BillingService { public boolean charge(double amt) { return amt > 0; } }\n",
    "src/main/java/com/acme/controller/BillingController.java": (
        "package com.acme.controller;\n"
        "import com.acme.service.BillingService;\n"
        "import org.springframework.web.bind.annotation.PostMapping;\n"
        "import org.springframework.web.bind.annotation.RestController;\n"
        "@RestController\npublic class BillingController {\n"
        "  private BillingService billingService;\n"
        "  @PostMapping(\"/charge\")\n  public boolean chargeEndpoint() { return billingService.charge(10.0); }\n"
        "}\n"
    ),
    "src/test/java/com/acme/BillingServiceTest.java": (
        "package com.acme;\nimport com.acme.service.BillingService;\nimport org.junit.jupiter.api.Test;\n"
        "public class BillingServiceTest { @Test void testCharge() { new BillingService().charge(5.0); } }\n"
    ),
}


def _wait_for_job(client: TestClient, headers: dict, job_id: str) -> dict:
    for _ in range(60):
        resp = client.get(f"/api/v1/analysis/{job_id}/status", headers=headers)
        assert resp.status_code == 200
        data = resp.json()
        if data["status"] in ("completed", "failed", "cancelled"):
            return data
        time.sleep(0.1)
    raise AssertionError("Timed out waiting for background job")


def test_end_to_end_workflows_and_three_sample_repos():
    with TestClient(app) as client:
        # 1. Register & Auth
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": "architect@impactiq.dev", "full_name": "Lead Architect", "password": "StrongPassword123!"},
        )
        assert reg.status_code == 201
        token = reg.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # 2. Upload Python v1 ZIP
        up1 = client.post(
            "/api/v1/uploads/zip",
            headers=headers,
            data={"project_name": "PyCommerce", "version_label": "v1.0"},
            files={"file": ("pycommerce-v1.zip", _zip_of(PYTHON_V1), "application/zip")},
        )
        assert up1.status_code == 202
        job1 = _wait_for_job(client, headers, up1.json()["job"]["id"])
        assert job1["status"] == "completed"
        project_id = up1.json()["project_id"]
        v1_id = up1.json()["version_id"]

        # Verify overview & dependency graph
        ov = client.get(f"/api/v1/projects/{project_id}", headers=headers)
        assert ov.status_code == 200
        ov_data = ov.json()
        assert ov_data["inventory"]["total_files"] == 6
        assert any(f["name"] == "FastAPI" for f in ov_data["frameworks"])
        assert len(ov_data["api_endpoints"]) == 1
        assert len(ov_data["db_models"]) == 1

        graph = client.get(f"/api/v1/projects/{project_id}/graph", headers=headers)
        assert graph.status_code == 200
        assert graph.json()["total_edges"] >= 4

        # 3. Upload Python v2 ZIP onto same project and compare v1 vs v2
        up2 = client.post(
            "/api/v1/uploads/zip",
            headers=headers,
            data={"project_id": project_id, "version_label": "v2.0"},
            files={"file": ("pycommerce-v2.zip", _zip_of(PYTHON_V2), "application/zip")},
        )
        assert up2.status_code == 202
        job2 = _wait_for_job(client, headers, up2.json()["job"]["id"])
        assert job2["status"] == "completed"
        v2_id = up2.json()["version_id"]

        comp = client.post(
            "/api/v1/changes/compare",
            headers=headers,
            json={
                "project_id": project_id,
                "compare_mode": "zip_snapshots",
                "base_version_id": v1_id,
                "head_version_id": v2_id,
            },
        )
        assert comp.status_code == 201
        comp_data = comp.json()
        assert comp_data["summary"]["total_changed_files"] == 1
        assert any(cs["symbol_name"] == "process_payment" for cs in comp_data["changed_symbols"])
        impacted_files = {ic["file_path"] for ic in comp_data["impacted_components"]}
        assert "app/services/invoice_service.py" in impacted_files
        assert "app/api/checkout.py" in impacted_files
        assert "tests/test_payment.py" in impacted_files

        ra = comp_data["risk_assessment"]
        assert 0 <= ra["overall_score"] <= 100
        assert ra["model_type"] == "deterministic_baseline_v1"
        assert len(comp_data["test_recommendations"]) >= 1

        # 4. AI Explanation (honest unavailable fallback without key) & Reports export (JSON/CSV/PDF)
        ai_resp = client.post(
            "/api/v1/ai/chat",
            headers=headers,
            json={
                "project_id": project_id,
                "change_id": comp_data["id"],
                "question": "Why does modifying process_payment affect checkout?",
            },
        )
        assert ai_resp.status_code == 200
        assert ai_resp.json()["status"] == "unavailable"
        assert "process_payment" in ai_resp.json()["response_text"] or "PyCommerce" in ai_resp.json()["response_text"]

        reports = client.get(f"/api/v1/reports?project_id={project_id}", headers=headers).json()
        assert len(reports) >= 2
        rep_id = reports[0]["id"]
        pdf_res = client.get(f"/api/v1/reports/{rep_id}/export?format=pdf", headers=headers)
        assert pdf_res.status_code == 200
        assert pdf_res.content.startswith(b"%PDF")
        csv_res = client.get(f"/api/v1/reports/{rep_id}/export?format=csv", headers=headers)
        assert csv_res.status_code == 200

        # 5. Test execution honest disabled state
        exec_res = client.post(
            "/api/v1/tests/execute",
            headers=headers,
            json={"change_id": comp_data["id"]},
        )
        assert exec_res.status_code == 200
        assert exec_res.json()["results"][0]["status"] == "not_executed"

        # 6. React/TS sample repo + v2 comparison
        up_ts1 = client.post(
            "/api/v1/uploads/zip",
            headers=headers,
            data={"project_name": "ReactDemo", "version_label": "v1"},
            files={"file": ("react-v1.zip", _zip_of(REACT_TS_V1), "application/zip")},
        )
        _wait_for_job(client, headers, up_ts1.json()["job"]["id"])
        ts_proj = up_ts1.json()["project_id"]
        ts_v1 = up_ts1.json()["version_id"]

        up_ts2 = client.post(
            "/api/v1/uploads/zip",
            headers=headers,
            data={"project_id": ts_proj, "version_label": "v2"},
            files={"file": ("react-v2.zip", _zip_of(REACT_TS_V2), "application/zip")},
        )
        _wait_for_job(client, headers, up_ts2.json()["job"]["id"])
        ts_v2 = up_ts2.json()["version_id"]

        ts_comp = client.post(
            "/api/v1/changes/compare",
            headers=headers,
            json={
                "project_id": ts_proj,
                "compare_mode": "zip_snapshots",
                "base_version_id": ts_v1,
                "head_version_id": ts_v2,
            },
        )
        assert ts_comp.status_code == 201
        ts_impacted = {ic["file_path"] for ic in ts_comp.json()["impacted_components"]}
        assert "src/hooks/useAuth.ts" in ts_impacted
        assert "src/components/LoginForm.tsx" in ts_impacted

        # 7. Java sample repo + manual selection comparison
        up_java = client.post(
            "/api/v1/uploads/zip",
            headers=headers,
            data={"project_name": "JavaBilling", "version_label": "v1"},
            files={"file": ("java-v1.zip", _zip_of(JAVA_V1), "application/zip")},
        )
        _wait_for_job(client, headers, up_java.json()["job"]["id"])
        java_proj = up_java.json()["project_id"]

        java_comp = client.post(
            "/api/v1/changes/compare",
            headers=headers,
            json={
                "project_id": java_proj,
                "compare_mode": "manual_files",
                "manual_files": ["src/main/java/com/acme/service/BillingService.java"],
            },
        )
        assert java_comp.status_code == 201
        java_impacted = {ic["file_path"] for ic in java_comp.json()["impacted_components"]}
        assert "src/main/java/com/acme/controller/BillingController.java" in java_impacted
        assert "src/test/java/com/acme/BillingServiceTest.java" in java_impacted

        # 8. Dashboard metrics reflect actual DB records
        dash = client.get("/api/v1/projects/dashboard", headers=headers)
        assert dash.status_code == 200
        assert dash.json()["total_projects"] == 3
        assert dash.json()["total_change_analyses"] == 3

        # 9. Authorization isolation check (second user cannot access first user's project)
        reg2 = client.post(
            "/api/v1/auth/register",
            json={"email": "other@impactiq.dev", "full_name": "Other User", "password": "StrongPassword123!"},
        )
        headers2 = {"Authorization": f"Bearer {reg2.json()['access_token']}"}
        assert client.get(f"/api/v1/projects/{project_id}", headers=headers2).status_code == 404
