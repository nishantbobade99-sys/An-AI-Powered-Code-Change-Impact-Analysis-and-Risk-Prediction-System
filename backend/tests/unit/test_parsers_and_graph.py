from __future__ import annotations

from app.graph.builder import build_dependency_graph
from app.graph.queries import bfs_traversal, reverse_dependencies, shortest_dependency_path
from app.parsers.java_parser import parse_java_file
from app.parsers.js_ts_parser import parse_js_ts_file
from app.parsers.python_parser import parse_python_file


def test_python_parser_and_graph_resolution():
    payment_code = """
class PaymentError(Exception):
    pass

def process_payment(order_id: int, amount: float) -> bool:
    if amount <= 0:
        raise PaymentError("invalid")
    return True
"""
    checkout_code = """
from fastapi import APIRouter
from app.services.payment_service import process_payment

router = APIRouter()

@router.post("/checkout")
def checkout(order_id: int):
    return process_payment(order_id, 49.99)
"""
    test_code = """
from app.services.payment_service import process_payment

def test_process_payment_valid():
    assert process_payment(1, 10.0) is True
"""
    pr_pay = parse_python_file("app/services/payment_service.py", payment_code)
    pr_chk = parse_python_file("app/api/checkout.py", checkout_code)
    pr_tst = parse_python_file("tests/test_payment.py", test_code, is_test=True)

    built = build_dependency_graph([pr_pay, pr_chk, pr_tst])
    g = built.nx_graph

    pay_uid = "app/services/payment_service.py::function::process_payment"
    chk_uid = "app/api/checkout.py::function::checkout"
    ep_uid = "app/api/checkout.py::api_endpoint::POST /checkout::checkout"
    tst_uid = "tests/test_payment.py::test_case::test_process_payment_valid"

    assert pay_uid in g
    assert chk_uid in g
    assert ep_uid in g
    assert tst_uid in g

    # Reverse dependencies of process_payment should include checkout, POST /checkout, and test_process_payment_valid
    rev = reverse_dependencies(g, pay_uid, max_depth=3)
    rev_uids = {item["symbol_uid"] for item in rev}
    assert chk_uid in rev_uids
    assert ep_uid in rev_uids
    assert tst_uid in rev_uids

    path = shortest_dependency_path(g, ep_uid, pay_uid)
    assert path == [ep_uid, chk_uid, pay_uid]


def test_js_ts_parser_and_graph():
    auth_ts = """
export function loginUser(email: string): boolean {
  return email.includes("@");
}
"""
    hook_ts = """
import { loginUser } from "../services/auth";

export const useAuth = () => {
  return loginUser("dev@impactiq.io");
};
"""
    pr_auth = parse_js_ts_file("src/services/auth.ts", auth_ts)
    pr_hook = parse_js_ts_file("src/hooks/useAuth.ts", hook_ts)
    built = build_dependency_graph([pr_auth, pr_hook])

    auth_uid = "src/services/auth.ts::function::loginUser"
    hook_uid = "src/hooks/useAuth.ts::function::useAuth"
    assert built.nx_graph.has_edge(hook_uid, auth_uid)


def test_java_parser_spring_and_junit():
    billing_java = """
package com.acme.service;

public class BillingService {
    public boolean charge(double amount) {
        return amount > 0;
    }
}
"""
    ctrl_java = """
package com.acme.controller;
import com.acme.service.BillingService;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class BillingController {
    private BillingService billingService;

    @PostMapping("/charge")
    public boolean handleCharge() {
        return billingService.charge(25.0);
    }
}
"""
    pr_svc = parse_java_file("src/main/java/com/acme/service/BillingService.java", billing_java)
    pr_ctrl = parse_java_file("src/main/java/com/acme/controller/BillingController.java", ctrl_java)
    built = build_dependency_graph([pr_svc, pr_ctrl])

    ep_uid = "src/main/java/com/acme/controller/BillingController.java::api_endpoint::POST /charge::BillingController.handleCharge"
    assert ep_uid in built.nx_graph
    assert any(e.edge_type == "IMPORTS" for e in built.edges)
