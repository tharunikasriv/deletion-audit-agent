"""
Tests for the Identity Resolver module.
Validates current and historical identifier reconstruction against the dataset.
"""

import sys
import os

# Add repo root and code dir to sys.path to avoid collision with standard library 'code'
repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
code_dir = os.path.join(repo_root, "code")
if repo_root not in sys.path:
    sys.path.insert(0, repo_root)
if code_dir not in sys.path:
    sys.path.insert(0, code_dir)

import unittest
import csv
import hashlib
from identity import IdentityResolver, UserProfile


class TestIdentityResolver(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.resolver = IdentityResolver(dataset_dir="dataset")
        cls.resolver.load()

    def test_total_users_loaded(self):
        """Verify all 850 customer records from user_identities.csv are loaded."""
        self.assertEqual(self.resolver.total_users(), 850)

    def test_sample_requests_resolution_coverage(self):
        """Verify 100% of the 32 sample requests resolve cleanly to a UserProfile."""
        sample_path = os.path.join("dataset", "sample_deletion_requests.csv")
        with open(sample_path, mode="r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            sample_requests = list(reader)

        self.assertEqual(len(sample_requests), 32)
        for req in sample_requests:
            email = req["email"]
            profile = self.resolver.resolve_by_email(email)
            self.assertIsNotNone(
                profile,
                f"Failed to resolve sample request email: {email} (case: {req['case_id']})"
            )
            self.assertTrue(profile.user_id.startswith("user_"))

    def test_evaluation_requests_resolution_coverage(self):
        """Verify 100% of the 518 evaluation requests resolve cleanly to a UserProfile."""
        eval_path = os.path.join("dataset", "deletion_requests.csv")
        with open(eval_path, mode="r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            eval_requests = list(reader)

        self.assertEqual(len(eval_requests), 518)
        unresolved = []
        for req in eval_requests:
            email = req["email"]
            profile = self.resolver.resolve_by_email(email)
            if not profile:
                unresolved.append(email)

        self.assertEqual(
            len(unresolved),
            0,
            f"Unresolved emails in evaluation dataset: {unresolved[:5]}"
        )

    def test_historical_email_resolution(self):
        """Verify that requests using old emails from user_audit_log.csv resolve to the correct user."""
        # Check a specific user who changed email
        audit_path = os.path.join("dataset", "user_audit_log.csv")
        email_changes = []
        with open(audit_path, mode="r", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if row["field_name"] == "email" and row["old_value"] and row["new_value"]:
                    email_changes.append(row)

        self.assertGreater(len(email_changes), 0)
        for change in email_changes[:10]:
            uid = change["user_id"]
            old_email = change["old_value"]
            new_email = change["new_value"]

            profile_from_old = self.resolver.resolve_by_email(old_email)
            profile_from_new = self.resolver.resolve_by_email(new_email)

            self.assertIsNotNone(profile_from_old, f"Old email {old_email} did not resolve")
            self.assertIsNotNone(profile_from_new, f"New email {new_email} did not resolve")
            self.assertEqual(profile_from_old.user_id, uid)
            self.assertEqual(profile_from_new.user_id, uid)

    def test_case_insensitivity(self):
        """Verify email lookups work regardless of casing."""
        profile = self.resolver.resolve_by_email("AMINA.ELMASRI@GMAIL.COM")
        self.assertIsNotNone(profile)
        self.assertEqual(profile.user_id, "user_01")

        profile2 = self.resolver.resolve_by_email("   amina.elmasri@gmail.com   ")
        self.assertIsNotNone(profile2)
        self.assertEqual(profile2.user_id, "user_01")

    def test_email_hash_generation_and_lookup(self):
        """Verify that SHA-256 email hashes match and can be queried."""
        user = self.resolver.resolve_by_id("user_01")
        self.assertIsNotNone(user)
        expected_hash = hashlib.sha256("amina.elmasri@gmail.com".encode("utf-8")).hexdigest()
        self.assertIn(expected_hash, user.email_hashes)

        # Lookup by hash
        user_by_hash = self.resolver.resolve_by_hash(expected_hash)
        self.assertIsNotNone(user_by_hash)
        self.assertEqual(user_by_hash.user_id, "user_01")

    def test_phone_resolution(self):
        """Verify resolution by phone number."""
        user = self.resolver.resolve_by_id("user_01")
        phone = user.current_phone
        user_by_phone = self.resolver.resolve_by_phone(phone)
        self.assertIsNotNone(user_by_phone)
        self.assertEqual(user_by_phone.user_id, "user_01")

    def test_search_terms_completeness(self):
        """Verify get_search_terms returns all relevant identifiers."""
        user = self.resolver.resolve_by_id("user_01")
        terms = user.get_search_terms()
        self.assertIn("user_01", terms)
        self.assertIn("amina.elmasri@gmail.com", terms)
        self.assertIn("Amina El-Masri", terms)
        self.assertIn(user.current_phone, terms)

    def test_safe_handling_of_invalid_inputs(self):
        """Verify None, empty strings, and non-existent identifiers return None safely."""
        self.assertIsNone(self.resolver.resolve_by_email(None))
        self.assertIsNone(self.resolver.resolve_by_email(""))
        self.assertIsNone(self.resolver.resolve_by_email("   "))
        self.assertIsNone(self.resolver.resolve_by_email("nonexistent.user@example.com"))
        self.assertIsNone(self.resolver.resolve_by_id(None))
        self.assertIsNone(self.resolver.resolve_by_id(""))
        self.assertIsNone(self.resolver.resolve_by_id("user_99999"))
        self.assertIsNone(self.resolver.resolve_by_phone(None))
        self.assertIsNone(self.resolver.resolve_by_phone(""))
        self.assertIsNone(self.resolver.resolve_by_hash(None))
        self.assertIsNone(self.resolver.resolve_by_hash(""))


if __name__ == "__main__":
    unittest.main()
