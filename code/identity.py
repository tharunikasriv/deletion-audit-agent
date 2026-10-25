"""
Identity Resolver Module for Ghost Data Still Exists.

Reconstructs current and historical customer identities using:
- dataset/user_identities.csv
- dataset/user_audit_log.csv
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set
import hashlib
import csv
import os


@dataclass
class UserProfile:
    """Represents a customer's unified identity graph."""
    user_id: str
    name: str
    current_email: str
    current_phone: str
    current_email_hash: str
    updated_at: str
    
    # Complete identifier sets (current + historical)
    emails: Set[str] = field(default_factory=set)           # normalized lowercase
    raw_emails: Set[str] = field(default_factory=set)       # original casing preserved
    phones: Set[str] = field(default_factory=set)           # all phone numbers seen
    email_hashes: Set[str] = field(default_factory=set)     # lowercase hex SHA-256 hashes
    
    # Full audit trail of identity changes
    audit_history: List[dict] = field(default_factory=list)

    def get_search_terms(self) -> Set[str]:
        """
        Returns all unique string identifiers that can link this customer
        to records in databases, logs, JSON snapshots, PDFs, and images.
        """
        terms = {self.user_id}
        if self.name and self.name.strip():
            terms.add(self.name.strip())
        for e in self.emails:
            terms.add(e)
        for re_case in self.raw_emails:
            terms.add(re_case)
        for p in self.phones:
            terms.add(p)
            # Add phone without spaces and special characters for flexible matching
            clean_digits = "".join(ch for ch in p if ch.isdigit() or ch == '+')
            if clean_digits:
                terms.add(clean_digits)
        for h in self.email_hashes:
            terms.add(h)
        return terms


class IdentityResolver:
    """
    Loads and indexes user identities and historical changes.
    Enables O(1) resolution by user_id, current/past email, phone, or email hash.
    """

    def __init__(self, dataset_dir: str = "dataset"):
        self.dataset_dir = dataset_dir
        self.users_by_id: Dict[str, UserProfile] = {}
        self.users_by_email: Dict[str, UserProfile] = {}       # lowercase email -> profile
        self.users_by_phone: Dict[str, UserProfile] = {}       # phone -> profile
        self.users_by_hash: Dict[str, UserProfile] = {}        # lowercase sha256 -> profile

    @staticmethod
    def compute_sha256(email: str) -> str:
        """Computes lowercase SHA-256 hash of normalized email."""
        clean_email = email.strip().lower()
        return hashlib.sha256(clean_email.encode("utf-8")).hexdigest()

    def load(self, dataset_dir: Optional[str] = None) -> "IdentityResolver":
        """Loads and indexes user_identities.csv and user_audit_log.csv."""
        base_dir = dataset_dir or self.dataset_dir
        identities_file = os.path.join(base_dir, "user_identities.csv")
        audit_file = os.path.join(base_dir, "user_audit_log.csv")

        if not os.path.exists(identities_file):
            raise FileNotFoundError(f"Identities file not found: {identities_file}")
        if not os.path.exists(audit_file):
            raise FileNotFoundError(f"Audit log file not found: {audit_file}")

        # 1. Load current identity snapshots
        with open(identities_file, mode="r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                uid = row["user_id"].strip()
                name = row["name"].strip()
                email_raw = row["email"].strip()
                email_norm = email_raw.lower()
                phone = row["phone"].strip()
                email_hash = row["email_hash"].strip().lower()
                updated_at = row["updated_at"].strip()

                profile = UserProfile(
                    user_id=uid,
                    name=name,
                    current_email=email_raw,
                    current_phone=phone,
                    current_email_hash=email_hash,
                    updated_at=updated_at,
                )

                if email_norm:
                    profile.emails.add(email_norm)
                    profile.raw_emails.add(email_raw)
                    # Automatically compute SHA-256 as well
                    computed_hash = self.compute_sha256(email_norm)
                    profile.email_hashes.add(computed_hash)

                if email_hash:
                    profile.email_hashes.add(email_hash)

                if phone:
                    profile.phones.add(phone)

                self.users_by_id[uid] = profile

        # 2. Enrich with historical changes from user_audit_log.csv
        with open(audit_file, mode="r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            audit_rows = list(reader)

        # Sort audit rows chronologically by event_time if available
        audit_rows.sort(key=lambda r: r.get("event_time", ""))

        for row in audit_rows:
            uid = row.get("user_id", "").strip()
            profile = self.users_by_id.get(uid)
            if not profile:
                continue

            field_name = row.get("field_name", "").strip()
            old_val = row.get("old_value", "").strip()
            new_val = row.get("new_value", "").strip()

            profile.audit_history.append(dict(row))

            if field_name == "email":
                for val in (old_val, new_val):
                    if val:
                        profile.raw_emails.add(val)
                        norm_e = val.lower()
                        profile.emails.add(norm_e)
                        profile.email_hashes.add(self.compute_sha256(norm_e))

            elif field_name == "phone":
                for val in (old_val, new_val):
                    if val:
                        profile.phones.add(val)

            elif field_name == "email_hash":
                for val in (old_val, new_val):
                    if val:
                        profile.email_hashes.add(val.lower())

        # 3. Build inverse lookup indices
        for profile in self.users_by_id.values():
            for e in profile.emails:
                self.users_by_email[e] = profile
            for p in profile.phones:
                self.users_by_phone[p] = profile
            for h in profile.email_hashes:
                self.users_by_hash[h] = profile

        return self

    def resolve_by_email(self, email: Optional[str]) -> Optional[UserProfile]:
        """Resolves a customer by current or historical email (case-insensitive)."""
        if not email or not email.strip():
            return None
        return self.users_by_email.get(email.strip().lower())

    def resolve_by_id(self, user_id: Optional[str]) -> Optional[UserProfile]:
        """Resolves a customer by stable user_id (e.g. 'user_01')."""
        if not user_id or not user_id.strip():
            return None
        return self.users_by_id.get(user_id.strip())

    def resolve_by_phone(self, phone: Optional[str]) -> Optional[UserProfile]:
        """Resolves a customer by current or historical phone number."""
        if not phone or not phone.strip():
            return None
        return self.users_by_phone.get(phone.strip())

    def resolve_by_hash(self, email_hash: Optional[str]) -> Optional[UserProfile]:
        """Resolves a customer by SHA-256 email hash."""
        if not email_hash or not email_hash.strip():
            return None
        return self.users_by_hash.get(email_hash.strip().lower())

    def resolve_request(self, email_or_id: Optional[str]) -> Optional[UserProfile]:
        """
        Generic resolver that attempts lookup by email first,
        then fallback to user_id.
        """
        if not email_or_id or not email_or_id.strip():
            return None
        target = email_or_id.strip()
        user = self.resolve_by_email(target)
        if user:
            return user
        return self.resolve_by_id(target)

    def total_users(self) -> int:
        return len(self.users_by_id)
