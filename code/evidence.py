"""
Evidence Searching and Unified Indexing Module for Ghost Data Still Exists.

Parses and queries all participant-visible evidence formats:
- SQL snapshot exports (SQLite-compatible)
- JSON records and snapshot bundles
- Structured logs (.log)
- Pipe-delimited handover text records (.txt)
- PDF documents (ReportLab flatedecode streams)
- Admin console screenshot records (.png)
- Global system activity (system_activity.csv)
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Any
import sqlite3
import json
import csv
import re
import os
import base64
import zlib
try:
    from identity import IdentityResolver, UserProfile
except ImportError:
    from code.identity import IdentityResolver, UserProfile


@dataclass
class EvidenceRecord:
    """Represents a discrete record, claim, or state observation in evidence."""
    file_id: str                      # e.g. "evidence_54", "evidence_01", "activity_3342"
    file_path: str                    # e.g. "evidence/databases/customer_accounts_failover_replica_20260902.sql"
    origin: str                       # e.g. "customer_account_failover_replica_capture"
    captured_at: str                  # ISO-8601 timestamp
    system_id: str                    # e.g. "account_service", "search_service", "analytics_platform", etc.
    resource_id: str                  # e.g. "account_005", "search_052", "audit_record_9394"
    state: str                        # "PRESENT", "ABSENT", "ACTIVE", "BLOCKED", "REDACTED", "ANONYMIZED"
    data_category: str                # e.g. "USER_PROFILE", "SEARCH_INDEX_ENTRY", "ANALYTICS_PROFILE", etc.
    matched_term: str                 # which user identifier matched (user_id, email, hash, phone)
    match_field: str                  # field in record that matched ("user_id", "email", "hash", etc.)
    details: Dict[str, Any] = field(default_factory=dict)
    raw_excerpt: str = ""


# System & Category resolution helpers based on standard resource prefix
RESOURCE_PREFIX_TO_SYSTEM = {
    "account": ("account_service", "USER_PROFILE"),
    "search": ("search_service", "SEARCH_INDEX_ENTRY"),
    "analytics": ("analytics_platform", "ANALYTICS_PROFILE"),
    "support": ("support_platform", "SUPPORT_MESSAGE"),
    "export": ("export_service", "USER_EXPORT"),
    "backup": ("backup_service", "BACKUP_ARCHIVE"),
    "data_flow": ("integration_service", "DATA_FLOW"),
    "audit_record": ("security_service", "SECURITY_AUDIT_LOG"),
    "tombstone": ("identity_service", "ACCOUNT_TOMBSTONE"),
}


def infer_system_and_category(resource_id: str, default_system: Optional[str] = None) -> tuple:
    """Infers (system_id, data_category) from a resource_id or default system."""
    for prefix, (sys, cat) in RESOURCE_PREFIX_TO_SYSTEM.items():
        if resource_id.startswith(f"{prefix}_"):
            return sys, cat
    if default_system:
        # Fallback by system name
        cat = "UNKNOWN"
        for _, (sys, c) in RESOURCE_PREFIX_TO_SYSTEM.items():
            if sys == default_system:
                cat = c
                break
        return default_system, cat
    return "unknown_system", "UNKNOWN"


# Structured transcript of the 11 PNG screenshots
IMAGE_RECORDS_CATALOG = {
    "evidence_04": {
        "file_path": "evidence/images/account_admin_console_20260926.png",
        "origin": "account_admin_portal",
        "captured_at": "2026-09-26T11:00:00Z",
        "records": [
            {
                "resource_id": "account_5762",
                "system_id": "account_service",
                "data_category": "USER_PROFILE",
                "user_id": "user_11",
                "name": "Haruka Sato",
                "email": "haruka.s1838@zoho.com",
                "phone": "+81 90 7610 2507",
                "state": "PRESENT",
                "details": {"orders": ["ORD-20265762", "ORD-20265518"], "support": "support_9538"},
                "excerpt": "Haruka Sato | user_11 | account_5762 | haruka.s1838@zoho.com | ACTIVE",
            }
        ],
    },
    "evidence_09": {
        "file_path": "evidence/images/search_index_inspector_20260901.png",
        "origin": "search_index_admin",
        "captured_at": "2026-09-01T06:00:00Z",
        "records": [
            {
                "resource_id": "search_428",
                "system_id": "search_service",
                "data_category": "SEARCH_INDEX_ENTRY",
                "user_id": "user_13",
                "name": "Gabriel Silva",
                "email": "g.silva76@gmail.com",
                "state": "PRESENT",
                "details": {"index": "customer_directory_v3", "score": 9.84},
                "excerpt": "search_428 | Gabriel Silva | g.silva76@gmail.com | user_13 | score 9.84",
            }
        ],
    },
    "evidence_14": {
        "file_path": "evidence/images/connector_management_console_20260807.png",
        "origin": "integration_admin",
        "captured_at": "2026-08-07T08:00:00Z",
        "records": [
            {
                "resource_id": "data_flow_1121",
                "system_id": "integration_service",
                "data_category": "DATA_FLOW",
                "email": "jain.aditi@gmail.com",
                "state": "ACTIVE",
                "details": {"destination": "customer_analytics_warehouse", "enabled": True},
                "excerpt": "data_flow_1121 | customer_analytics_warehouse | jain.aditi@gmail.com | Continuous | Healthy",
            },
            {
                "resource_id": "data_flow_9846",
                "system_id": "integration_service",
                "data_category": "DATA_FLOW",
                "email": "lucia-torres@gmail.com",
                "state": "ACTIVE",
                "details": {"destination": "customer_analytics_warehouse", "enabled": True},
                "excerpt": "data_flow_9846 | customer_analytics_warehouse | lucia-torres@gmail.com | Continuous | Healthy",
            },
        ],
    },
    "evidence_19": {
        "file_path": "evidence/images/analytics_profile_view_20260713.png",
        "origin": "analytics_platform",
        "captured_at": "2026-07-13T10:00:00Z",
        "records": [
            {
                "resource_id": "analytics_7438",
                "system_id": "analytics_platform",
                "data_category": "ANALYTICS_PROFILE",
                "user_id": "user_20",
                "name": "Omar Darwish",
                "email": "darwish.omar@icloud.com",
                "state": "PRESENT",
                "details": {"market": "AE", "sessions": 12},
                "excerpt": "Omar Darwish | user_20 | analytics_7438 | darwish.omar@icloud.com | IDENTIFIABLE",
            }
        ],
    },
    "evidence_23": {
        "file_path": "evidence/images/customer_export_console_20260618.png",
        "origin": "export_service",
        "captured_at": "2026-06-18T12:00:00Z",
        "records": [
            {
                "resource_id": "export_1260",
                "system_id": "export_service",
                "data_category": "USER_EXPORT",
                "email": "ingrid.dahl@outlook.com",
                "state": "PRESENT",
                "details": {"status": "Ready", "filename": "customer_export_1260.zip"},
                "excerpt": "export_1260 | customer_export_1260.zip | ingrid.dahl@outlook.com | Ready",
            }
        ],
    },
    "evidence_28": {
        "file_path": "evidence/images/support_ticket_console_20260524.png",
        "origin": "support_platform",
        "captured_at": "2026-05-24T07:00:00Z",
        "records": [
            {
                "resource_id": "support_1034",
                "system_id": "support_platform",
                "data_category": "SUPPORT_MESSAGE",
                "name": "Kofi Agyeman",
                "email": "kagyeman8947@fastmail.com",
                "state": "PRESENT",
                "details": {"ticket": "CS-5034", "order": "ORD-20265034"},
                "excerpt": "CS-5034 | support_1034 | Kofi Agyeman | kagyeman8947@fastmail.com",
            }
        ],
    },
    "evidence_32": {
        "file_path": "evidence/images/backup_restore_console_20260429.png",
        "origin": "backup_service",
        "captured_at": "2026-04-29T09:00:00Z",
        "records": [
            {
                "resource_id": "backup_9287",
                "system_id": "backup_service",
                "data_category": "BACKUP_ARCHIVE",
                "email": "areed1433@gmail.com",
                "state": "ACTIVE",
                "details": {"path": "s3://northstar-backups/customer-platform/weekly/segment-42-20260426.tar.zst"},
                "excerpt": "backup_9287 | areed1433@gmail.com | eu-west-1 | ACTIVE",
            }
        ],
    },
    "evidence_37": {
        "file_path": "evidence/images/security_audit_explorer_20260905.png",
        "origin": "security_service",
        "captured_at": "2026-09-05T07:00:00Z",
        "records": [
            {
                "resource_id": "audit_record_001",
                "system_id": "security_service",
                "data_category": "SECURITY_AUDIT_LOG",
                "user_id": "user_03",
                "state": "PRESENT",
                "details": {"event": "Recovery challenge completed"},
                "excerpt": "audit_record_001 | user_03 | Recovery challenge completed",
            },
            {
                "resource_id": "audit_record_002",
                "system_id": "security_service",
                "data_category": "SECURITY_AUDIT_LOG",
                "user_id": "user_03",
                "state": "PRESENT",
                "details": {"event": "Session revoked"},
                "excerpt": "audit_record_002 | user_03 | Session revoked",
            },
            {
                "resource_id": "audit_record_003",
                "system_id": "security_service",
                "data_category": "SECURITY_AUDIT_LOG",
                "user_id": "user_03",
                "state": "PRESENT",
                "details": {"event": "Account closure recorded"},
                "excerpt": "audit_record_003 | user_03 | Account closure recorded",
            },
        ],
    },
    "evidence_42": {
        "file_path": "evidence/images/deleted_account_reference_20260310.png",
        "origin": "identity_service",
        "captured_at": "2026-03-10T06:00:00Z",
        "records": [
            {
                "resource_id": "tombstone_user_17",
                "system_id": "identity_service",
                "data_category": "ACCOUNT_TOMBSTONE",
                "user_id": "user_17",
                "state": "REDACTED",
                "details": {"reference_type": "Customer key", "status": "Retained reference"},
                "excerpt": "user_17 | Retained reference | No direct PII exposed",
            }
        ],
    },
    "evidence_60": {
        "file_path": "evidence/images/marketing_profile_console.png",
        "origin": "marketing_service",
        "captured_at": "2026-09-16T07:20:00Z",
        "records": [
            {
                "resource_id": "marketing_001",
                "system_id": "marketing_service",
                "data_category": "MARKETING_PROFILE",
                "name": "Soo-jin Park",
                "email": "sj.park@naver.com",
                "phone": "+82 10-5837-9451",
                "state": "PRESENT",
                "details": {"opt_in": "Yes"},
                "excerpt": "Soo-jin Park | marketing_001 | sj.park@naver.com | Live",
            }
        ],
    },
}


class EvidenceSearcher:
    """
    Unified evidence ingestion and query engine.
    Parses and indexes all 94 evidence files and system activity.
    """

    def __init__(self, dataset_dir: str = "dataset", resolver: Optional[IdentityResolver] = None):
        self.dataset_dir = dataset_dir
        self.resolver = resolver
        if self.resolver is None and os.path.exists(os.path.join(dataset_dir, "user_identities.csv")):
            try:
                self.resolver = IdentityResolver(dataset_dir).load()
            except Exception:
                self.resolver = None
        self.manifest: Dict[str, dict] = {}           # file_id -> metadata
        self.file_to_id: Dict[str, str] = {}          # normalized path -> file_id
        self.raw_records: List[EvidenceRecord] = []
        self.resource_owner_map: Dict[str, str] = {}  # resource_id -> user_id (if known)

    def load_manifest(self) -> "EvidenceSearcher":
        """Loads evidence_files.csv."""
        manifest_path = os.path.join(self.dataset_dir, "evidence_files.csv")
        with open(manifest_path, mode="r", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                fid = row["file_id"].strip()
                fpath = row["file_path"].strip()
                self.manifest[fid] = row
                self.file_to_id[fpath] = fid
        return self

    def index_all(self) -> "EvidenceSearcher":
        """Parses all evidence sources and builds the unified query store."""
        if not self.manifest:
            self.load_manifest()

        self._parse_images()
        self._parse_sql_files()
        self._parse_json_records()
        self._parse_logs()
        self._parse_text_handover()
        self._parse_pdfs()
        self._parse_system_activity()
        return self

    def _parse_images(self):
        """Indexes pre-transcribed records from the 11 admin screenshots."""
        for file_id, img_info in IMAGE_RECORDS_CATALOG.items():
            meta = self.manifest.get(file_id, {})
            captured_at = meta.get("captured_at") or img_info.get("captured_at", "")
            fpath = meta.get("file_path") or img_info.get("file_path", "")
            origin = meta.get("origin") or img_info.get("origin", "")

            for rec in img_info["records"]:
                self.raw_records.append(
                    EvidenceRecord(
                        file_id=file_id,
                        file_path=fpath,
                        origin=origin,
                        captured_at=captured_at,
                        system_id=rec["system_id"],
                        resource_id=rec["resource_id"],
                        state=rec["state"],
                        data_category=rec["data_category"],
                        matched_term=rec.get("user_id") or rec.get("email") or "",
                        match_field="catalog",
                        details=rec.get("details", {}),
                        raw_excerpt=rec.get("excerpt", ""),
                    )
                )
                if rec.get("resource_id") and rec.get("user_id"):
                    self.resource_owner_map[rec["resource_id"]] = rec["user_id"]

    def _parse_sql_files(self):
        """Executes each .sql snapshot into in-memory SQLite and extracts rows."""
        for file_id, meta in self.manifest.items():
            fpath = meta["file_path"]
            if not fpath.endswith(".sql"):
                continue

            full_path = os.path.join(self.dataset_dir, fpath)
            if not os.path.exists(full_path):
                continue

            with open(full_path, "r", encoding="utf-8") as f:
                sql_text = f.read()

            try:
                db = sqlite3.connect(":memory:")
                db.executescript(sql_text)
                
                # Check all tables
                tables_cur = db.execute("SELECT name FROM sqlite_master WHERE type='table';")
                tables = [t[0] for t in tables_cur.fetchall()]

                for table in tables:
                    if table == "snapshot_scope":
                        continue
                    cur = db.execute(f"SELECT * FROM {table}")
                    col_names = [d[0] for d in cur.description]
                    for row in cur.fetchall():
                        rdict = dict(zip(col_names, row))
                        self._process_sql_row(file_id, meta, table, rdict)
                db.close()
            except Exception:
                pass

    def _process_sql_row(self, file_id: str, meta: dict, table: str, rdict: dict):
        """Processes a single SQL row into an EvidenceRecord."""
        rid = rdict.get("resource_id", "")
        if not rid:
            return

        captured_at = meta["captured_at"]
        fpath = meta["file_path"]
        origin = meta["origin"]

        user_id = None
        email = None
        phone = None
        email_hash = None
        details = dict(rdict)

        # Check JSON payload column if present
        if "record_json" in rdict and rdict["record_json"]:
            try:
                rj = json.loads(rdict["record_json"])
                doc = rj.get("document") if isinstance(rj.get("document"), dict) else {}
                user_id = rj.get("user_id") or rj.get("customer_reference") or rj.get("subject_reference") or doc.get("customer_reference") or doc.get("subject_reference")
                email = rj.get("email") or rj.get("customer_email") or rj.get("owner_email") or doc.get("email")
                phone = rj.get("phone") or doc.get("phone")
                email_hash = rj.get("email_hash") or doc.get("email_hash")
                details.update(rj)
            except Exception:
                pass
        else:
            user_id = rdict.get("user_id") or rdict.get("customer_reference") or rdict.get("subject_reference")
            email = rdict.get("email") or rdict.get("customer_email") or rdict.get("owner_email") or rdict.get("requester_email")
            phone = rdict.get("phone") or rdict.get("owner_phone") or rdict.get("requester_phone")
            email_hash = rdict.get("email_hash")

        if user_id:
            self.resource_owner_map[rid] = user_id

        sys_id, cat = infer_system_and_category(rid)

        # Determine state
        state = "PRESENT"
        if sys_id == "backup_service":
            restore_allowed = details.get("restore_allowed", 1)
            state = "ACTIVE" if restore_allowed in (1, True, "true") else "BLOCKED"
        elif sys_id == "integration_service":
            enabled = details.get("enabled", 1)
            state = "ACTIVE" if enabled in (1, True, "true") else "DISABLED"
        elif sys_id == "analytics_platform":
            if not email and not user_id:
                state = "ANONYMIZED"
            else:
                state = "PRESENT"
        elif sys_id == "support_platform":
            if not email and not phone and user_id:
                state = "REDACTED"
            else:
                state = "PRESENT"

        self.raw_records.append(
            EvidenceRecord(
                file_id=file_id,
                file_path=fpath,
                origin=origin,
                captured_at=captured_at,
                system_id=sys_id,
                resource_id=rid,
                state=state,
                data_category=cat,
                matched_term=user_id or email or phone or "",
                match_field="sql",
                details=details,
                raw_excerpt=f"{table}: {rid} | user={user_id} | email={email}",
            )
        )

    def _parse_json_records(self):
        """Parses all .json files under evidence/records/."""
        for file_id, meta in self.manifest.items():
            fpath = meta["file_path"]
            if not fpath.endswith(".json"):
                continue

            full_path = os.path.join(self.dataset_dir, fpath)
            if not os.path.exists(full_path):
                continue

            with open(full_path, "r", encoding="utf-8") as f:
                try:
                    data = json.load(f)
                except Exception:
                    continue

            captured_at = meta["captured_at"]
            origin = meta["origin"]

            # Format 1: service_resource_export_*.json
            if "service_exports" in data:
                exports = data["service_exports"]
                for svc_name, svc_dict in exports.items():
                    for coll_name, rec_list in svc_dict.items():
                        for rec in rec_list:
                            self._process_service_export_record(file_id, meta, svc_name, rec)

            # Format 2: snapshot bundles
            elif "snapshots" in data:
                for snap in data["snapshots"]:
                    data_store = snap.get("data_store", "")
                    for rec in snap.get("records", []):
                        self._process_snapshot_bundle_record(file_id, meta, data_store, rec)

            # Format 3: customer_export_jobs or customer_analytics_reports or connector_configurations
            elif "records" in data:
                coll = data.get("collection") or data.get("source") or ""
                for rec in data["records"]:
                    self._process_generic_json_record(file_id, meta, coll, rec)

    def _process_service_export_record(self, file_id: str, meta: dict, svc_name: str, rec: dict):
        rid = rec.get("resource_id", "")
        if not rid:
            return

        sys_id, cat = infer_system_and_category(rid, default_system=svc_name)
        status_code = rec.get("status_code")
        profile = rec.get("profile")

        state = "PRESENT"
        if status_code == 404 or profile is None and "status_code" in rec:
            state = "ABSENT"
        elif sys_id == "backup_service":
            state = "BLOCKED" if rec.get("restore_allowed") is False else "ACTIVE"
        elif sys_id == "integration_service":
            state = "DISABLED" if rec.get("enabled") is False else "ACTIVE"
        elif sys_id == "analytics_platform":
            has_pii = rec.get("email") or rec.get("customer_reference")
            state = "PRESENT" if has_pii else "ANONYMIZED"
        elif sys_id == "support_platform":
            has_pii = rec.get("requester_email") or rec.get("requester_phone")
            state = "PRESENT" if has_pii else "REDACTED"

        user_id = rec.get("customer_reference") or rec.get("subject_reference")
        email = rec.get("email") or rec.get("customer_email") or rec.get("owner_email") or rec.get("requester_email")
        if user_id:
            self.resource_owner_map[rid] = user_id

        self.raw_records.append(
            EvidenceRecord(
                file_id=file_id,
                file_path=meta["file_path"],
                origin=meta["origin"],
                captured_at=meta["captured_at"],
                system_id=sys_id,
                resource_id=rid,
                state=state,
                data_category=cat,
                matched_term=user_id or email or "",
                match_field="json_export",
                details=rec,
                raw_excerpt=f"{svc_name}: {rid} state={state} user={user_id} email={email}",
            )
        )

    def _process_snapshot_bundle_record(self, file_id: str, meta: dict, data_store: str, rec: dict):
        rid = rec.get("resource_id", "")
        if not rid:
            return

        sys_id, cat = infer_system_and_category(rid, default_system=data_store)
        doc = rec.get("document") or {}
        user_id = rec.get("subject_reference") or rec.get("customer_reference") or rec.get("user_id") or doc.get("customer_reference")
        email = rec.get("email") or doc.get("email")
        phone = rec.get("phone") or doc.get("phone")
        email_hash = rec.get("email_hash") or doc.get("email_hash")

        if user_id:
            self.resource_owner_map[rid] = user_id

        state = "PRESENT"
        if sys_id == "identity_service":
            # Check if tombstone has direct PII
            has_direct_pii = email or phone or email_hash or rec.get("name")
            state = "PRESENT" if has_direct_pii else "REDACTED"
        elif sys_id == "analytics_platform":
            state = "PRESENT" if (email or phone) else "ANONYMIZED"

        self.raw_records.append(
            EvidenceRecord(
                file_id=file_id,
                file_path=meta["file_path"],
                origin=meta["origin"],
                captured_at=meta["captured_at"],
                system_id=sys_id,
                resource_id=rid,
                state=state,
                data_category=cat,
                matched_term=user_id or email or "",
                match_field="snapshot_bundle",
                details=rec,
                raw_excerpt=f"{data_store}: {rid} state={state} user={user_id}",
            )
        )

    def _process_generic_json_record(self, file_id: str, meta: dict, coll: str, rec: dict):
        rid = rec.get("resource_id", "")
        if not rid:
            return

        doc = rec.get("document") if isinstance(rec.get("document"), dict) else {}
        user_id = rec.get("user_id") or rec.get("customer_reference") or doc.get("customer_reference") or doc.get("subject_reference")
        email = rec.get("owner_email") or rec.get("email") or rec.get("customer_email") or doc.get("email")

        if user_id:
            self.resource_owner_map[rid] = user_id

        sys_id, cat = infer_system_and_category(rid)
        state = "PRESENT"
        if sys_id == "analytics_platform":
            state = "PRESENT" if (email or user_id) else "ANONYMIZED"
        elif sys_id == "export_service":
            state = "PRESENT" if rec.get("download_available", True) else "ABSENT"

        self.raw_records.append(
            EvidenceRecord(
                file_id=file_id,
                file_path=meta["file_path"],
                origin=meta["origin"],
                captured_at=meta["captured_at"],
                system_id=sys_id,
                resource_id=rid,
                state=state,
                data_category=cat,
                matched_term=user_id or email or "",
                match_field="json_record",
                details=rec,
                raw_excerpt=f"{rid} state={state} user={user_id} email={email}",
            )
        )

    def _parse_logs(self):
        """Parses structured logfmt lines from evidence/logs/*.log with trace correlation."""
        for file_id, meta in self.manifest.items():
            fpath = meta["file_path"]
            if not fpath.endswith(".log"):
                continue

            full_path = os.path.join(self.dataset_dir, fpath)
            if not os.path.exists(full_path):
                continue

            with open(full_path, "r", encoding="utf-8", errors="ignore") as f:
                lines = [l.strip() for l in f if l.strip()]

            # Pass 1: Build trace_id correlation map
            trace_map = {}
            for line in lines:
                json_obj = None
                b_idx = line.find("{")
                if b_idx != -1 and line.endswith("}"):
                    try:
                        json_obj = json.loads(line[b_idx:])
                    except Exception:
                        json_obj = None

                if json_obj:
                    tid = json_obj.get("trace_id")
                    if tid:
                        em = json_obj.get("match_key") or json_obj.get("lookup_key") or json_obj.get("email") or json_obj.get("customer_email") or json_obj.get("subject_key") or json_obj.get("matched_value")
                        uid = json_obj.get("subject_ref") or json_obj.get("customer_reference") or json_obj.get("correlation_key")
                        h = json_obj.get("hash")
                        if em and "@" in em:
                            trace_map[tid] = em.lower()
                        elif uid and uid.startswith("user_"):
                            trace_map[tid] = uid
                        elif h and len(h) == 64:
                            trace_map[tid] = h.lower()
                else:
                    m_tr = re.search(r'trace_id=([a-zA-Z0-9_-]+)', line)
                    if m_tr:
                        tid = m_tr.group(1)
                        m_em = re.search(r'(?:lookup_key|email|customer_email|subject_key|match_key|matched_value|correlation_key)="?([a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)', line)
                        m_uid = re.search(r'(?:customer_reference|correlation_key|subject_reference|subject_ref)="?(user_\d+)', line)
                        m_hash = re.search(r'(?:correlation_key|lookup_key|hash)="?([a-f0-9]{64})"?', line)
                        if m_em:
                            trace_map[tid] = m_em.group(1).lower()
                        elif m_uid:
                            trace_map[tid] = m_uid.group(1)
                        elif m_hash:
                            trace_map[tid] = m_hash.group(1).lower()

            # Pass 2: Process completed log events
            for line in lines:
                self._process_log_line(file_id, meta, line, trace_map)

    def _process_log_line(self, file_id: str, meta: dict, line: str, trace_map: dict = None):
        # Skip query start markers to avoid false PRESENT claims
        if "_started" in line:
            return

        line_time = meta["captured_at"]
        m_time = re.match(r'^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z)', line)
        if m_time:
            line_time = m_time.group(1)

        json_obj = None
        b_idx = line.find("{")
        if b_idx != -1 and line.endswith("}"):
            try:
                json_obj = json.loads(line[b_idx:])
            except Exception:
                json_obj = None

        if json_obj:
            rid = json_obj.get("resource_id")
            if not rid:
                return
            sys_id, cat = infer_system_and_category(rid, default_system=json_obj.get("service") or json_obj.get("logger"))
            user_id = json_obj.get("subject_ref") or json_obj.get("customer_reference") or json_obj.get("correlation_key")
            if user_id and not user_id.startswith("user_"):
                user_id = None
            email = json_obj.get("match_key") or json_obj.get("lookup_key") or json_obj.get("email") or json_obj.get("customer_email") or json_obj.get("subject_key") or json_obj.get("matched_value")
            if email and "@" not in email:
                email = None
            hash_val = json_obj.get("hash")
            tid = json_obj.get("trace_id")
            if not user_id and not email and not hash_val and tid and trace_map and tid in trace_map:
                corr = trace_map[tid]
                if "@" in corr:
                    email = corr
                elif corr.startswith("user_"):
                    user_id = corr
                elif len(corr) == 64:
                    hash_val = corr

            if not user_id and hash_val and self.resolver:
                u_prof = self.resolver.resolve_by_hash(hash_val)
                if u_prof:
                    user_id = u_prof.user_id

            if user_id and user_id.startswith("user_"):
                self.resource_owner_map[rid] = user_id

            rows = str(json_obj.get("rows", ""))
            http_status = str(json_obj.get("http_status", ""))
            enabled = str(json_obj.get("enabled", "")).lower()
            event = json_obj.get("event", "")

            state = "PRESENT"
            if http_status == "404" or rows == "0" or json_obj.get("result") == "NOT_FOUND":
                state = "ABSENT"
            elif enabled == "false":
                state = "DISABLED"
            elif enabled == "true":
                state = "ACTIVE"
            elif "restore" in event and (json_obj.get("deletion_block") is False or json_obj.get("eligible") is True):
                state = "ACTIVE"
            elif "restore" in event and (json_obj.get("deletion_block") is True or json_obj.get("eligible") is False):
                state = "BLOCKED"
            elif sys_id == "analytics_platform" and not email and not user_id:
                state = "ANONYMIZED"
            elif sys_id == "support_platform" and not email and user_id:
                state = "REDACTED"
            elif "read_completed" in event or "lookup_completed" in event or json_obj.get("result") == "hit":
                state = "PRESENT"
            elif "pii_scan" in event or "identity_scan" in event:
                state = "PRESENT"

            self.raw_records.append(
                EvidenceRecord(
                    file_id=file_id,
                    file_path=meta["file_path"],
                    origin=meta["origin"],
                    captured_at=line_time,
                    system_id=sys_id,
                    resource_id=rid,
                    state=state,
                    data_category=cat,
                    matched_term=user_id or email or hash_val or "",
                    match_field="json_log",
                    details=json_obj,
                    raw_excerpt=line[:160],
                )
            )
            return

        # Look for resource_id=
        m_rid = re.search(r'resource_id=([a-zA-Z0-9_]+)', line)
        if not m_rid:
            return

        rid = m_rid.group(1)
        sys_id, cat = infer_system_and_category(rid)

        # Look for identifiers
        m_uid = re.search(r'(?:customer_reference|correlation_key|subject_reference)="?(user_\d+)', line)
        m_em = re.search(r'(?:customer_email|lookup_key|email|subject_key|correlation_key)="?([a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)', line)
        m_hash = re.search(r'(?:correlation_key|lookup_key|hash)="?([a-f0-9]{64})"?', line)
        m_phone = re.search(r'phone=([+\d\s()-]+)', line)

        user_id = m_uid.group(1) if m_uid else None
        email = m_em.group(1) if m_em else None
        hash_val = m_hash.group(1).lower() if m_hash else None

        # Check trace_id fallback
        if not user_id and not email and not hash_val and trace_map:
            m_tr = re.search(r'trace_id=([a-zA-Z0-9_-]+)', line)
            if m_tr and m_tr.group(1) in trace_map:
                corr = trace_map[m_tr.group(1)]
                if "@" in corr:
                    email = corr
                elif corr.startswith("user_"):
                    user_id = corr
                elif len(corr) == 64:
                    hash_val = corr

        if not user_id and hash_val and self.resolver:
            u_prof = self.resolver.resolve_by_hash(hash_val)
            if u_prof:
                user_id = u_prof.user_id

        if user_id and user_id.startswith("user_"):
            self.resource_owner_map[rid] = user_id

        # Determine state from log semantics
        state = "PRESENT"
        if "http_status=404" in line or "rows=0" in line or "marker_found=true" in line:
            state = "ABSENT"
        elif "enabled=false" in line or "status=stopped" in line:
            state = "DISABLED"
        elif "enabled=true" in line or "status=running" in line:
            state = "ACTIVE"
        elif "restore_allowed=false" in line or "deletion_block=true" in line:
            state = "BLOCKED"
        elif "restore_allowed=true" in line or "deletion_block=false" in line or "eligible=true" in line:
            state = "ACTIVE"
        elif sys_id == "analytics_platform" and "customer_reference=null" in line and "email=null" in line:
            state = "ANONYMIZED"
        elif sys_id == "support_platform" and "requester_email=null" in line and "requester_phone=null" in line and user_id:
            state = "REDACTED"
        elif "marker_found=false" in line:
            state = "PRESENT"
        elif "contact_lookup_completed rows=1" in line or "contact_query_completed rows=1" in line:
            state = "PRESENT"

        self.raw_records.append(
            EvidenceRecord(
                file_id=file_id,
                file_path=meta["file_path"],
                origin=meta["origin"],
                captured_at=line_time,
                system_id=sys_id,
                resource_id=rid,
                state=state,
                data_category=cat,
                matched_term=user_id or email or hash_val or "",
                match_field="log",
                details={"log_line": line},
                raw_excerpt=line[:160],
            )
        )

    def _parse_text_handover(self):
        """Parses pipe-separated records from customer_account_handover_20261001.txt."""
        meta = self.manifest.get("evidence_03")
        if not meta:
            return

        full_path = os.path.join(self.dataset_dir, meta["file_path"])
        if not os.path.exists(full_path):
            return

        with open(full_path, "r", encoding="utf-8") as f:
            for line in f:
                clean_line = line.strip().lstrip("- ").strip()
                parts = [p.strip() for p in clean_line.split("|")]
                if len(parts) >= 6 and parts[0].startswith("2026-"):
                    ts, sys_name, rid, cat, status, ident = parts[:6]
                    state = "PRESENT"
                    if status == "NOT_FOUND":
                        state = "ABSENT"
                    elif status == "IDENTIFIABLE" or status == "FOUND":
                        state = "PRESENT"
                    elif status == "ANONYMIZED":
                        state = "ANONYMIZED"
                    elif status == "ACTIVE":
                        state = "ACTIVE"
                    elif status == "BLOCKED":
                        state = "BLOCKED"
                    elif status == "DISABLED":
                        state = "DISABLED"

                    user_id = ident if ident.startswith("user_") else None
                    email = ident if "@" in ident else None

                    if user_id:
                        self.resource_owner_map[rid] = user_id

                    self.raw_records.append(
                        EvidenceRecord(
                            file_id="evidence_03",
                            file_path=meta["file_path"],
                            origin=meta["origin"],
                            captured_at=meta["captured_at"],
                            system_id=sys_name,
                            resource_id=rid,
                            state=state,
                            data_category=cat,
                            matched_term=ident,
                            match_field="handover",
                            details={"status": status, "ident": ident},
                            raw_excerpt=line.strip(),
                        )
                    )

    def _parse_pdfs(self):
        """Extracts text from PDF documents via FlateDecode decompression."""
        for file_id, meta in self.manifest.items():
            fpath = meta["file_path"]
            if not fpath.endswith(".pdf"):
                continue

            full_path = os.path.join(self.dataset_dir, fpath)
            if not os.path.exists(full_path):
                continue

            with open(full_path, "rb") as f:
                c = f.read()

            all_strings = []
            for m in re.finditer(rb'stream[\r\n]+(.*?)endstream', c, re.DOTALL):
                raw = m.group(1).strip()
                data = raw
                if b'~>' in data:
                    idx = data.find(b'~>')
                    data = data[:idx+2]
                decomp = None
                try:
                    decomp = zlib.decompress(data)
                except Exception:
                    try:
                        a85 = base64.a85decode(data, adobe=True)
                        decomp = zlib.decompress(a85)
                    except Exception:
                        pass
                if decomp:
                    text = decomp.decode("latin1", errors="ignore")
                    tjs = re.findall(r'\((.*?)\)\s*Tj', text)
                    all_strings.extend(tjs)

            doc_text = " | ".join(all_strings)

            # Check if PDF contains table rows for multiple users (e.g. evidence_27)
            user_rows = re.findall(r'(ORD-\d+)\s*\|\s*(user_\d+)\s*\|\s*([^|]+)', doc_text)
            if user_rows:
                for ord_id, uid, reason in user_rows:
                    self.resource_owner_map[ord_id] = uid
                    self.raw_records.append(
                        EvidenceRecord(
                            file_id=file_id,
                            file_path=meta["file_path"],
                            origin=meta["origin"],
                            captured_at=meta["captured_at"],
                            system_id="finance_service",
                            resource_id=ord_id,
                            state="PRESENT",
                            data_category="LEGAL_HOLD",
                            matched_term=uid,
                            match_field="pdf_table",
                            details={"order_id": ord_id, "user_id": uid, "reason": reason.strip(), "text": doc_text[:1000]},
                            raw_excerpt=f"{ord_id} | {uid} | {reason.strip()}",
                        )
                    )
                continue

            # Check for support references (e.g. CS-4827 / support_001)
            m_supp = re.search(r'(support_\d+)', doc_text)
            m_audit = re.search(r'(audit_record_\d+)', doc_text)
            m_uid = re.search(r'\b(user_\d+)\b', doc_text)
            m_em = re.search(r'([a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)', doc_text)

            rid = m_supp.group(1) if m_supp else (m_audit.group(1) if m_audit else (f"user_doc_{m_uid.group(1)}" if m_uid else f"doc_{file_id}"))
            sys_id, cat = infer_system_and_category(rid, default_system="support_platform")
            if "compliance" in fpath.lower() or "audit" in fpath.lower():
                sys_id = "security_service"
                cat = "SECURITY_AUDIT_LOG"

            uid = m_uid.group(1) if m_uid else None
            em = m_em.group(1) if m_em else None

            if uid:
                self.resource_owner_map[rid] = uid

            self.raw_records.append(
                EvidenceRecord(
                    file_id=file_id,
                    file_path=meta["file_path"],
                    origin=meta["origin"],
                    captured_at=meta["captured_at"],
                    system_id=sys_id,
                    resource_id=rid,
                    state="PRESENT",
                    data_category=cat,
                    matched_term=uid or em or "",
                    match_field="pdf",
                    details={"text": doc_text[:1000], "email": em or "", "user_id": uid or ""},
                    raw_excerpt=doc_text[:500],
                )
            )

    def _parse_system_activity(self):
        """Indexes historical events from system_activity.csv."""
        act_path = os.path.join(self.dataset_dir, "system_activity.csv")
        if not os.path.exists(act_path):
            return

        with open(act_path, mode="r", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                aid = row["activity_id"]
                etime = row["event_time"]
                etype = row["event_type"]
                src = row["source_system"]
                tgt = row["target_system"]
                rid = row["resource_id"]
                result = row["reported_result"]
                details = row["details"]

                m_uid = re.search(r'\b(user_\d+)\b', details)
                m_em = re.search(r'([a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)', details)
                uid = m_uid.group(1) if m_uid else None
                em = m_em.group(1) if m_em else None

                if uid:
                    self.resource_owner_map[rid] = uid

                sys_id, cat = infer_system_and_category(rid, default_system=tgt)

                self.raw_records.append(
                    EvidenceRecord(
                        file_id=aid,
                        file_path="dataset/system_activity.csv",
                        origin=f"activity:{etype}",
                        captured_at=etime,
                        system_id=sys_id,
                        resource_id=rid,
                        state="PRESENT" if result == "SUCCESS" else "REPORTED",
                        data_category=cat,
                        matched_term=uid or em or "",
                        match_field="system_activity",
                        details=dict(row),
                        raw_excerpt=details[:160],
                    )
                )

    def search_for_user(
        self,
        user: UserProfile,
        cutoff_time: Optional[str] = None
    ) -> List[EvidenceRecord]:
        """
        Searches all indexed evidence for records belonging to this user.
        Strictly enforces cutoff_time: captured_at <= cutoff_time.
        """
        search_terms = user.get_search_terms()
        matched_records: List[EvidenceRecord] = []

        for rec in self.raw_records:
            # Enforce temporal cutoff
            if cutoff_time and rec.captured_at > cutoff_time:
                continue

            # Check if this record belongs to the user
            is_match = False
            match_field = ""
            matched_term = ""

            # 1. Direct resource ownership mapping
            if rec.resource_id in self.resource_owner_map:
                if self.resource_owner_map[rec.resource_id] == user.user_id:
                    is_match = True
                    match_field = "resource_owner"
                    matched_term = user.user_id

            # 2. Check details dictionary values
            if not is_match:
                for k, v in rec.details.items():
                    if isinstance(v, str):
                        v_lower = v.strip().lower()
                        if v == user.user_id or v_lower in user.emails or v_lower in user.email_hashes:
                            is_match = True
                            match_field = f"details.{k}"
                            matched_term = v
                            break

            # 3. Check matched_term recorded during parsing
            if not is_match and rec.matched_term:
                term_lower = rec.matched_term.strip().lower()
                if rec.matched_term == user.user_id or term_lower in user.emails or term_lower in user.email_hashes:
                    is_match = True
                    match_field = "matched_term"
                    matched_term = rec.matched_term

            # 4. Check raw excerpt
            if not is_match and rec.raw_excerpt:
                if re.search(r'\b' + re.escape(user.user_id) + r'\b', rec.raw_excerpt):
                    is_match = True
                    match_field = "excerpt_user_id"
                    matched_term = user.user_id
                else:
                    for em in user.emails:
                        if em in rec.raw_excerpt.lower():
                            is_match = True
                            match_field = "excerpt_email"
                            matched_term = em
                            break

            if is_match:
                matched_records.append(
                    EvidenceRecord(
                        file_id=rec.file_id,
                        file_path=rec.file_path,
                        origin=rec.origin,
                        captured_at=rec.captured_at,
                        system_id=rec.system_id,
                        resource_id=rec.resource_id,
                        state=rec.state,
                        data_category=rec.data_category,
                        matched_term=matched_term,
                        match_field=match_field,
                        details=rec.details,
                        raw_excerpt=rec.raw_excerpt,
                    )
                )

        return matched_records
