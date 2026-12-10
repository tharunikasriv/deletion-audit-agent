"""
Tests for Evidence Searching and Unified Indexing Module.
Verifies parsing and querying of SQL, JSON, logs, text, PDFs, and images.
"""

import sys
import os

# Add repo root and code dir to sys.path
repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
code_dir = os.path.join(repo_root, "code")
if repo_root not in sys.path:
    sys.path.insert(0, repo_root)
if code_dir not in sys.path:
    sys.path.insert(0, code_dir)

import unittest
from identity import IdentityResolver
from evidence import EvidenceSearcher, EvidenceRecord


class TestEvidenceSearcher(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.resolver = IdentityResolver(dataset_dir="dataset").load()
        cls.searcher = EvidenceSearcher(dataset_dir="dataset").index_all()

    def test_manifest_and_records_indexed(self):
        """Verify all 94 manifest files and parsed records are loaded."""
        self.assertEqual(len(self.searcher.manifest), 94)
        self.assertGreater(len(self.searcher.raw_records), 500)

    def test_sql_evidence_lookup(self):
        """Verify SQL database parsing finds lingering account_005 in evidence_54."""
        user = self.resolver.resolve_by_email("leila.haddad@yahoo.com")  # case_05 (user_05)
        self.assertIsNotNone(user)
        records = self.searcher.search_for_user(user, cutoff_time="2026-09-08T13:40:00Z")
        
        # Check evidence_54 finding
        ev54_records = [r for r in records if r.file_id == "evidence_54"]
        self.assertGreater(len(ev54_records), 0)
        self.assertTrue(any(r.resource_id == "account_005" and r.state == "PRESENT" for r in ev54_records))

    def test_json_evidence_lookup(self):
        """Verify JSON export parsing finds export_001 in evidence_59."""
        user = self.resolver.resolve_by_email("gabriel.costa@proton.me")  # case_08 (user_08)
        self.assertIsNotNone(user)
        records = self.searcher.search_for_user(user, cutoff_time="2026-09-14T16:10:00Z")

        ev59_records = [r for r in records if r.file_id == "evidence_59"]
        self.assertGreater(len(ev59_records), 0)
        self.assertTrue(any(r.resource_id == "export_001" and r.state == "PRESENT" for r in ev59_records))

    def test_pdf_evidence_lookup(self):
        """Verify PDF text decompression finds support_001 in delivery_correction_attachment.pdf."""
        user = self.resolver.resolve_by_email("priya.raman@gmail.com")  # case_07 (user_07)
        self.assertIsNotNone(user)
        records = self.searcher.search_for_user(user, cutoff_time="2026-09-12T08:00:00Z")

        ev58_records = [r for r in records if r.file_id == "evidence_58"]
        self.assertGreater(len(ev58_records), 0)
        self.assertTrue(any(r.resource_id == "support_001" and r.system_id == "support_platform" for r in ev58_records))

    def test_log_evidence_lookup_with_historical_hash(self):
        """Verify structured log parsing finds analytics_9914 via correlation_key hash."""
        user = self.resolver.resolve_by_email("minjun.kim@gmail.com")  # case_12 (user_12)
        self.assertIsNotNone(user)
        records = self.searcher.search_for_user(user, cutoff_time="2026-09-15T12:00:00Z")

        ev01_records = [r for r in records if r.file_id == "evidence_01"]
        self.assertGreater(len(ev01_records), 0)
        # Should match analytics_9914
        self.assertTrue(any(r.resource_id == "analytics_9914" and r.state == "PRESENT" for r in ev01_records))

    def test_text_handover_evidence_lookup(self):
        """Verify pipe-delimited text handover parsing finds records for case_11."""
        user = self.resolver.resolve_by_email("novak.tomasz@icloud.com")  # case_11 (user_32)
        self.assertIsNotNone(user)
        records = self.searcher.search_for_user(user, cutoff_time="2026-10-01T12:00:00Z")

        ev03_records = [r for r in records if r.file_id == "evidence_03"]
        self.assertGreater(len(ev03_records), 0)
        res_ids = {r.resource_id for r in ev03_records}
        self.assertIn("search_052", res_ids)
        self.assertIn("analytics_2034", res_ids)
        self.assertIn("data_flow_9522", res_ids)

    def test_tombstone_redacted_vs_exposed_pii(self):
        """Verify evidence_51 distinguishes clean tombstone from exposed PII tombstone."""
        # Clean tombstone: user_541 (case_31)
        user_clean = self.resolver.resolve_by_id("user_541")
        self.assertIsNotNone(user_clean)
        clean_recs = self.searcher.search_for_user(user_clean, cutoff_time="2026-09-15T12:00:00Z")
        tomb_clean = [r for r in clean_recs if r.resource_id == "tombstone_440"]
        self.assertGreater(len(tomb_clean), 0)
        self.assertEqual(tomb_clean[0].state, "REDACTED")

        # Exposed PII tombstone: user_542 (case_32)
        user_pii = self.resolver.resolve_by_id("user_542")
        self.assertIsNotNone(user_pii)
        pii_recs = self.searcher.search_for_user(user_pii, cutoff_time="2026-09-15T12:00:00Z")
        tomb_pii = [r for r in pii_recs if r.resource_id == "tombstone_9178"]
        self.assertGreater(len(tomb_pii), 0)
        self.assertEqual(tomb_pii[0].state, "PRESENT")

    def test_image_evidence_lookup(self):
        """Verify image screenshot catalog finds user_11 account_admin_console."""
        user = self.resolver.resolve_by_id("user_11")
        self.assertIsNotNone(user)
        records = self.searcher.search_for_user(user, cutoff_time="2026-09-27T13:00:00Z")

        ev04_records = [r for r in records if r.file_id == "evidence_04"]
        self.assertGreater(len(ev04_records), 0)
        self.assertEqual(ev04_records[0].resource_id, "account_5762")

    def test_temporal_cutoff_enforcement(self):
        """Verify evidence captured strictly after cutoff_time is omitted."""
        user = self.resolver.resolve_by_email("leila.haddad@yahoo.com")  # case_05
        # Cutoff BEFORE evidence_54 (2026-09-02T23:00:00Z)
        early_records = self.searcher.search_for_user(user, cutoff_time="2026-09-01T00:00:00Z")
        self.assertFalse(any(r.file_id == "evidence_54" for r in early_records))

        # Cutoff AFTER evidence_54
        valid_records = self.searcher.search_for_user(user, cutoff_time="2026-09-03T00:00:00Z")
        self.assertTrue(any(r.file_id == "evidence_54" for r in valid_records))


if __name__ == "__main__":
    unittest.main()
