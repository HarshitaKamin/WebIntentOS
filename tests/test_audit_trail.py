"""
tests/test_audit_trail.py — Comprehensive tests for STEP 9 Intelligent Audit Trail,
Lifecycle Recording, RBAC, Search/Filters, Immutability, and CSV Export.
"""

import os
import re
import tempfile
import unittest
from pathlib import Path

from app import create_app
from database.init_db import init_database
from database.seed import seed_database
from models import AuditLog, User, Workflow, db
from services.audit_service import record_planning_audit
from services.workflow_executor import execute_workflow


class AuditTrailTestCase(unittest.TestCase):
    """Covers all 9 required STEP 9 Audit Trail test scenarios."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_step9.db"
        self.prev_db_url = os.environ.get("DATABASE_URL")
        os.environ["DATABASE_URL"] = f"sqlite:///{self.db_path.as_posix()}"

        self.app = create_app(
            "development",
            initialize_db=False,
            config_overrides={
                "TESTING": True,
                "SQLALCHEMY_DATABASE_URI": f"sqlite:///{self.db_path.as_posix()}",
                "DATABASE_DIR": Path(self.temp_dir.name),
                "DEFAULT_DB_PATH": self.db_path,
                "CSRF_ENABLED": True,
            },
        )
        init_database(self.app)
        seed_database(self.app)
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()
        if self.prev_db_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = self.prev_db_url
        self.temp_dir.cleanup()

    def _login(
        self,
        client=None,
        email: str = "admin@intentflow.edu",
        password: str = "admin123",
    ) -> None:
        target = client or self.client
        get_resp = target.get("/login")
        match = re.search(
            r'name="csrf_token"\s+value="([^"]+)"',
            get_resp.get_data(as_text=True),
        )
        self.assertIsNotNone(match)
        target.post(
            "/login",
            data={
                "identifier": email,
                "password": password,
                "csrf_token": match.group(1),
            },
        )

    def test_01_and_02_planning_and_full_execution_lifecycle_audit(self) -> None:
        self._login()

        # TEST 1: Submit valid attendance query and verify planning audit events recorded
        plan_res = self.client.post(
            "/api/workflow/plan",
            json={"message": "Find 5th semester CSE students with attendance below 75%."},
        )
        self.assertEqual(plan_res.status_code, 200)
        wf_id = plan_res.get_json()["workflow_id"]

        wf_audits = self.client.get(f"/api/audit/workflow/{wf_id}").get_json()
        self.assertEqual(wf_audits["count"], 1)
        initial = wf_audits["items"][0]
        self.assertEqual(initial["status"], "PENDING")
        self.assertEqual(initial["permission_status"], "GRANTED")
        self.assertEqual(initial["approval_status"], "PENDING")
        stages = [ev["stage"] for ev in initial["timeline_events"]]
        self.assertIn("GOAL_SUBMITTED", stages)
        self.assertIn("INTENT_DETECTION", stages)
        self.assertIn("PARAMETER_EXTRACTION", stages)
        self.assertIn("PERMISSION_VALIDATION", stages)
        self.assertIn("WORKFLOW_PLANNING", stages)

        # TEST 2: Approve & execute and verify full chronological history
        self.assertEqual(
            self.client.post(f"/api/workflow/approve/{wf_id}", json={"confirm": True}).status_code,
            200,
        )
        exe_res = self.client.post(f"/api/workflow/execute/{wf_id}", json={}).get_json()
        self.assertTrue(exe_res["success"])
        audit_id = exe_res["audit_id"]

        detail = self.client.get(f"/api/audit/{audit_id}").get_json()
        self.assertEqual(detail["status"], "SUCCESS")
        self.assertEqual(detail["approval_status"], "APPROVED")
        self.assertEqual(detail["execution_status"], "COMPLETED")
        self.assertEqual(detail["verification_status"], "VERIFIED")
        self.assertEqual(detail["ui_update_status"], "UPDATED")
        self.assertEqual(detail["result_count"], 5)

        final_stages = [ev["stage"] for ev in detail["timeline_events"]]
        for expected in ("APPROVAL", "EXECUTION_STARTED", "VERIFICATION", "UI_UPDATE", "AUDIT_COMPLETION"):
            self.assertIn(expected, final_stages)

        # UI pages render cleanly
        self.assertEqual(self.client.get("/audit").status_code, 200)
        detail_html = self.client.get(f"/audit/{audit_id}").get_data(as_text=True)
        self.assertIn("Chronological Lifecycle Timeline", detail_html)

    def test_03_04_05_rejection_permission_failure_and_execution_error(self) -> None:
        self._login()

        # TEST 3: Reject workflow and verify rejection recorded
        plan_rej = self.client.post(
            "/api/workflow/plan",
            json={"message": "Show 5th semester CSE students."},
        ).get_json()
        wf_rej = plan_rej["workflow_id"]
        rej_res = self.client.post(
            f"/api/workflow/reject/{wf_rej}",
            json={"reason": "Not required now"},
        )
        self.assertEqual(rej_res.status_code, 200)
        self.assertEqual(rej_res.get_json()["status"], "REJECTED")

        rej_audit = self.client.get(f"/api/audit/workflow/{wf_rej}").get_json()["items"][0]
        self.assertEqual(rej_audit["approval_status"], "REJECTED")
        self.assertEqual(rej_audit["status"], "BLOCKED")
        self.assertIn("Not required now", rej_audit["error_message"])

        # TEST 4: Workflow with insufficient permissions records permission failure event
        with self.app.app_context():
            admin_user = User.query.filter_by(email="admin@intentflow.edu").first()
            perm_audit = record_planning_audit(
                user_id=admin_user.id,
                original_request="Delete student 1IF23CS001",
                workflow_payload={
                    "success": True,
                    "workflow_id": "WF-PERM-DENIED",
                    "intent": "VIEW_STUDENT",
                    "confidence": 0.9,
                    "required_permissions": ["students.delete"],
                    "steps": [{"step_id": "STEP-001", "action": "DELETE_STUDENT"}],
                    "execution_order": ["STEP-001"],
                },
                persisted_workflow_id=None,
            )
            self.assertEqual(perm_audit.permission_status, "DENIED")
            self.assertEqual(perm_audit.status, "BLOCKED")
            self.assertIn("students.delete", perm_audit.error_message)

            # TEST 5: Execution failure records error logging
            fail_wf = Workflow(
                workflow_id="WF-AUDIT-FAIL-SIM",
                user_id=admin_user.id,
                original_request="Simulate execution failure",
                intent_name="FILTER_ATTENDANCE",
                workflow_json={
                    "requires_approval": True,
                    "steps": [
                        {
                            "step_id": "STEP-001",
                            "action": "FETCH_ATTENDANCE",
                            "depends_on": [],
                            "parameters": {},
                            "expected_output": "attendance_records",
                        }
                    ],
                    "execution_order": ["STEP-001"],
                },
                status="APPROVED",
                risk_level="LOW",
                approved_by_user_id=admin_user.id,
            )
            db.session.add(fail_wf)
            db.session.commit()

            def boom_runner(*_args):
                raise RuntimeError("Simulated database read timeout")

            fail_res, fail_code = execute_workflow("WF-AUDIT-FAIL-SIM", admin_user, step_runner=boom_runner)
            self.assertEqual(fail_code, 500)
            fail_audit = db.session.get(AuditLog, fail_res["audit_id"])
            self.assertEqual(fail_audit.status, "FAILED")
            self.assertEqual(fail_audit.execution_status, "FAILED")
            self.assertIn("Simulated database read timeout", fail_audit.error_message)

    def test_06_07_08_09_search_rbac_csv_export_and_immutability(self) -> None:
        # Admin creates one audit log; Super Admin creates another
        self._login(self.client, "admin@intentflow.edu", "admin123")
        wf_admin = self.client.post(
            "/api/workflow/plan",
            json={"message": "Show 5th semester CSE students."},
        ).get_json()["workflow_id"]
        self.client.post(f"/api/workflow/approve/{wf_admin}", json={"confirm": True})
        admin_exec = self.client.post(f"/api/workflow/execute/{wf_admin}", json={}).get_json()
        admin_audit_id = admin_exec["audit_id"]

        super_client = self.app.test_client()
        self._login(super_client, "superadmin@intentflow.edu", "superadmin123")
        wf_super = super_client.post(
            "/api/workflow/plan",
            json={"message": "Find students who failed more than two subjects."},
        ).get_json()["workflow_id"]
        super_exec = super_client.post(f"/api/workflow/approve/{wf_super}", json={"confirm": True})
        self.assertEqual(super_exec.status_code, 200)
        super_audit_id = super_client.get(f"/api/audit/workflow/{wf_super}").get_json()["items"][0]["id"]

        # TEST 7: ADMIN cannot view SUPER_ADMIN's audit log; SUPER_ADMIN sees ALL logs
        self.assertEqual(self.client.get(f"/api/audit/{super_audit_id}").status_code, 403)
        self.assertEqual(self.client.get(f"/api/audit/workflow/{wf_super}").status_code, 403)
        self.assertEqual(super_client.get(f"/api/audit/{admin_audit_id}").status_code, 200)
        self.assertEqual(super_client.get("/api/audit/stats").get_json()["total_events"], 2)
        self.assertEqual(self.client.get("/api/audit/stats").get_json()["total_events"], 1)

        # TEST 6: Search and filters query actual DB
        filtered = super_client.get("/api/audit?status=SUCCESS&intent=FILTER_STUDENTS").get_json()
        self.assertEqual(filtered["pagination"]["total"], 1)
        self.assertEqual(filtered["items"][0]["workflow_id"], wf_admin)

        search_res = super_client.get("/api/audit?search=failed+more+than+two").get_json()
        self.assertEqual(search_res["pagination"]["total"], 1)
        self.assertEqual(search_res["items"][0]["workflow_id"], wf_super)

        # TEST 8: Export filtered CSV excluding credentials/secrets
        csv_resp = super_client.get("/api/audit/export?status=SUCCESS")
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn("text/csv", csv_resp.content_type)
        csv_body = csv_resp.get_data(as_text=True)
        self.assertIn(wf_admin, csv_body)
        self.assertNotIn(wf_super, csv_body)
        self.assertNotIn("password_hash", csv_body)
        self.assertNotIn("admin123", csv_body)

        # TEST 9: Audit records cannot be modified or deleted (403)
        self.assertEqual(
            self.client.put(f"/api/audit/{admin_audit_id}", json={"status": "FAILED"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.patch(f"/api/audit/{admin_audit_id}", json={"status": "FAILED"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.delete(f"/api/audit/{admin_audit_id}").status_code,
            403,
        )
        self.assertEqual(
            super_client.delete(f"/api/audit/{admin_audit_id}").status_code,
            403,
        )


if __name__ == "__main__":
    unittest.main()
