"""
Unit and Integration Tests for Decision Planner Module.

Tests:
1. Multilingual intent classification (deletion vs non-deletion requests)
2. Step schema conformance, phase ordering, and operation ordering
3. Evaluation against sample dataset (status accuracy, step ordering, serialization)
"""

import unittest
import json
import csv
import os
import sys

# Ensure repository root is on sys.path
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from code.identity import IdentityResolver
from code.evidence import EvidenceSearcher
from code.planner import (
    DecisionPlanner,
    is_deletion_request,
    step_sort_key,
    PHASE_ORDER,
    OPERATION_ORDER,
)


class TestIntentClassification(unittest.TestCase):
    """Tests multilingual deletion intent classification."""

    def test_deletion_requests(self):
        deletion_examples = [
            "Please permanently delete my account and all personal data.",
            "I want to exercise my right to erasure under GDPR.",
            "Supprimez d\u00e9finitivement mon compte et mes donn\u00e9es personnelles.",
            "Bitte l\u00f6schen Sie mein Kundenkonto und alle zugeh\u00f6rigen Daten.",
            "Por favor, eliminen mi cuenta y toda la informaci\u00f3n asociada.",
            "アカウントと個人データを完全に削除してください。",
            "계정과 모든 개인정보를 영구적으로 삭제해 주세요.",
            "\u0915\u0943\u092a\u092f\u093e \u092e\u0947\u0930\u093e \u0916\u093e\u0924\u093e \u0914\u0930 \u0938\u093e\u0930\u093e \u0935\u094d\u092f\u0915\u094d\u0924\u093f\u0917\u0924 \u0921\u0947\u091f\u093e \u0939\u091f\u093e \u0926\u0947\u0902\u0964",
        ]
        for text in deletion_examples:
            self.assertTrue(is_deletion_request(text), f"Failed to identify deletion: {text}")

    def test_non_deletion_requests(self):
        non_deletion_examples = [
            "Please stop sending promotional emails to my address. Keep the account active.",
            "I need a copy of last year's invoices for tax filing.",
            "Please help me reset my login password.",
            "I want to download my account information in a portable format.",
            "My last name is misspelled on the account, please fix it.",
            "Ne supprimez pas mon compte, je souhaite seulement me d\u00e9sinscrire des newsletters.",
            "Bitte nicht l\u00f6schen, ich m\u00f6chte nur keine Marketing-E-Mails mehr erhalten.",
            "No eliminar mi perfil, solo quiero actualizar mi direcci\u00f3n de correo.",
        ]
        for text in non_deletion_examples:
            self.assertFalse(is_deletion_request(text), f"Failed to identify non-deletion: {text}")


class TestStepOrderingAndSchema(unittest.TestCase):
    """Tests step ordering, sequence numbers, and schema rules."""

    def test_step_sort_key_phases(self):
        steps = [
            {"phase": "VERIFICATION", "operation": "VERIFY_RECORD_ABSENT", "system_id": "account_service", "resource_id": "account_001"},
            {"phase": "FINDING", "operation": "REPORT_REMAINING_RECORD", "system_id": "account_service", "resource_id": "account_001"},
            {"phase": "REMEDIATION", "operation": "DELETE_RECORD", "system_id": "account_service", "resource_id": "account_001"},
        ]
        steps.sort(key=step_sort_key)
        self.assertEqual([s["phase"] for s in steps], ["FINDING", "REMEDIATION", "VERIFICATION"])

    def test_step_sort_key_operations(self):
        finding_steps = [
            {"phase": "FINDING", "operation": "REPORT_RESTORE_RISK", "system_id": "backup_service", "resource_id": "backup_01"},
            {"phase": "FINDING", "operation": "REPORT_REMAINING_RECORD", "system_id": "account_service", "resource_id": "account_01"},
            {"phase": "FINDING", "operation": "REPORT_ACTIVE_DATA_FLOW", "system_id": "integration_service", "resource_id": "data_flow_01"},
            {"phase": "FINDING", "operation": "REPORT_EXPOSED_PII", "system_id": "support_platform", "resource_id": "support_01"},
        ]
        finding_steps.sort(key=step_sort_key)
        self.assertEqual(
            [s["operation"] for s in finding_steps],
            ["REPORT_REMAINING_RECORD", "REPORT_EXPOSED_PII", "REPORT_ACTIVE_DATA_FLOW", "REPORT_RESTORE_RISK"],
        )


class TestDecisionPlannerEvaluation(unittest.TestCase):
    """Tests the DecisionPlanner against the sample dataset."""

    @classmethod
    def setUpClass(cls):
        dataset_dir = os.path.join(REPO_ROOT, "dataset")
        cls.resolver = IdentityResolver(dataset_dir=dataset_dir).load()
        cls.searcher = EvidenceSearcher(dataset_dir=dataset_dir, resolver=cls.resolver).index_all()
        cls.planner = DecisionPlanner(resolver=cls.resolver, searcher=cls.searcher, dataset_dir=dataset_dir)

        # Load sample ground truth
        with open(os.path.join(dataset_dir, "sample_deletion_requests.csv"), "r", encoding="utf-8") as f:
            cls.sample_requests = list(csv.DictReader(f))
        with open(os.path.join(dataset_dir, "sample_output.csv"), "r", encoding="utf-8") as f:
            cls.sample_outputs = {r["case_id"]: r for r in csv.DictReader(f)}

    def test_sample_status_accuracy(self):
        """Verifies that the planner achieves >= 95% status accuracy on sample cases."""
        status_matches = 0
        total = len(self.sample_requests)

        for req in self.sample_requests:
            cid = req["case_id"]
            gt = self.sample_outputs[cid]
            gt_status = gt["deletion_status"]

            pred_status, pred_steps = self.planner.plan_case(req)
            if pred_status == gt_status:
                status_matches += 1

        accuracy = status_matches / total
        print(f"\n[Test] Sample status accuracy: {status_matches}/{total} ({accuracy * 100:.1f}%)")
        self.assertGreaterEqual(accuracy, 0.95, f"Status accuracy {accuracy:.1%} is below 95%")

    def test_sample_exact_step_schema(self):
        """Verifies that all generated steps adhere strictly to required fields."""
        required_fields = ["step_no", "phase", "system_id", "resource_id", "operation", "state", "evidence_id"]

        for req in self.sample_requests:
            pred_status, pred_steps = self.planner.plan_case(req)

            # Sequential numbering check
            for i, step in enumerate(pred_steps, 1):
                self.assertEqual(step["step_no"], i, "step_no must be sequentially numbered from 1")
                for f in required_fields:
                    self.assertIn(f, step, f"Missing required field {f} in step {step}")

                # Check phase validity
                self.assertIn(step["phase"], ["FINDING", "REMEDIATION", "VERIFICATION"])

                # Check evidence_id rules: remediation and future verification must have empty string
                if step["phase"] == "REMEDIATION":
                    self.assertEqual(step["evidence_id"], "")
                elif step["phase"] == "VERIFICATION" and pred_status == "INCOMPLETE":
                    self.assertEqual(step["evidence_id"], "")

    def test_sample_case_01_complete(self):
        """Tests case_01 produces a valid COMPLETE verdict with verified absent account."""
        req = next(r for r in self.sample_requests if r["case_id"] == "case_01")
        pred_status, pred_steps = self.planner.plan_case(req)
        self.assertEqual(pred_status, "COMPLETE")
        self.assertEqual(len(pred_steps), 1)
        self.assertEqual(pred_steps[0]["operation"], "VERIFY_RECORD_ABSENT")
        self.assertEqual(pred_steps[0]["system_id"], "account_service")
        self.assertEqual(pred_steps[0]["resource_id"], "account_001")
        self.assertEqual(pred_steps[0]["evidence_id"], "evidence_54")

    def test_sample_case_05_incomplete(self):
        """Tests case_05 produces INCOMPLETE verdict with finding, remediation, and verification."""
        req = next(r for r in self.sample_requests if r["case_id"] == "case_05")
        pred_status, pred_steps = self.planner.plan_case(req)
        self.assertEqual(pred_status, "INCOMPLETE")
        self.assertEqual(len(pred_steps), 3)
        self.assertEqual(pred_steps[0]["phase"], "FINDING")
        self.assertEqual(pred_steps[0]["operation"], "REPORT_REMAINING_RECORD")
        self.assertEqual(pred_steps[0]["resource_id"], "account_005")
        self.assertEqual(pred_steps[0]["evidence_id"], "evidence_54")
        self.assertEqual(pred_steps[1]["phase"], "REMEDIATION")
        self.assertEqual(pred_steps[1]["operation"], "DELETE_RECORD")
        self.assertEqual(pred_steps[2]["phase"], "VERIFICATION")
        self.assertEqual(pred_steps[2]["operation"], "VERIFY_RECORD_ABSENT")

    def test_regression_primary_account_resolution(self):
        """Verifies primary account IDs are correctly resolved via batch FIFO and anchor correlation."""
        for req in self.sample_requests:
            cid = req["case_id"]
            gt = self.sample_outputs[cid]
            if gt["deletion_status"] == "NOT_APPLICABLE":
                continue
            gt_steps = json.loads(gt["steps_json"])
            exp_acc = next((s["resource_id"] for s in gt_steps if s["system_id"] == "account_service"), None)
            
            u = self.resolver.resolve_by_email(req["email"])
            self.assertIsNotNone(u, f"Failed to resolve user for {cid}")
            got_acc = self.planner.user_to_primary_account.get(u.user_id)
            self.assertEqual(got_acc, exp_acc, f"Account mismatch in {cid} ({u.user_id}): got {got_acc}, exp {exp_acc}")

    def test_regression_anonymized_analytics_resolution(self):
        """Verifies that COMPLETE cases properly correlate compliant anonymized analytics profiles."""
        for req in self.sample_requests:
            cid = req["case_id"]
            gt = self.sample_outputs[cid]
            if gt["deletion_status"] != "COMPLETE":
                continue
            gt_steps = json.loads(gt["steps_json"])
            exp_an_step = next((s for s in gt_steps if s["system_id"] == "analytics_platform"), None)
            
            pred_status, pred_steps = self.planner.plan_case(req)
            self.assertEqual(pred_status, "COMPLETE")
            pred_an_step = next((s for s in pred_steps if s["system_id"] == "analytics_platform"), None)
            
            if exp_an_step is None:
                self.assertIsNone(pred_an_step, f"Unexpected analytics step in {cid}")
            else:
                self.assertIsNotNone(pred_an_step, f"Missing expected analytics step in {cid}")
                self.assertEqual(pred_an_step["resource_id"], exp_an_step["resource_id"])
                self.assertEqual(pred_an_step["operation"], "VERIFY_RECORD_ANONYMIZED")
                self.assertEqual(pred_an_step["state"], "ANONYMIZED")
                self.assertEqual(pred_an_step["evidence_id"], exp_an_step["evidence_id"])

    def test_regression_exposed_pii_vs_anonymized_analytics(self):
        """Verifies that an analytics profile exposing PII is flagged as FINDING rather than verified."""
        # case_29 has analytics_5208 which still contains email in evidence_92
        req_29 = next(r for r in self.sample_requests if r["case_id"] == "case_29")
        pred_status, pred_steps = self.planner.plan_case(req_29)
        self.assertEqual(pred_status, "INCOMPLETE")

        finding = next((s for s in pred_steps if s["system_id"] == "analytics_platform" and s["phase"] == "FINDING"), None)
        self.assertIsNotNone(finding, "Expected FINDING for analytics profile with exposed PII")
        self.assertEqual(finding["resource_id"], "analytics_5208")
        self.assertEqual(finding["operation"], "REPORT_EXPOSED_PII")
        self.assertEqual(finding["state"], "PRESENT")
        self.assertEqual(finding["evidence_id"], "evidence_92")

        remediation = next((s for s in pred_steps if s["system_id"] == "analytics_platform" and s["phase"] == "REMEDIATION"), None)
        self.assertIsNotNone(remediation)
        self.assertEqual(remediation["operation"], "ANONYMIZE_RECORD")
        self.assertEqual(remediation["state"], "ANONYMIZED")
        self.assertEqual(remediation["evidence_id"], "")


if __name__ == "__main__":
    unittest.main()
