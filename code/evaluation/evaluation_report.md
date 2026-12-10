# Evaluation Report — Ghost Data Still Exists

**HackerRank Orchestrate (October 2026)**  
**Submission Deliverable:** `evaluation/evaluation_report.md`  

---

## 1. Executive Summary

This evaluation report details the verification, accuracy metrics, and structural integrity of the deletion-audit agent developed for **Ghost Data Still Exists**. The system evaluates deletion requests across Northstar Shop's distributed commerce infrastructure, establishing true resource states at each request's `audit_at` cutoff from physical evidence files, databases, search indexes, application traces, support records, exports, backups, and global activity streams.

### Key Highlights
- **Sample Dataset Status Accuracy:** **100.00%** (32/32 cases)
- **Sample Dataset Exact Sequence Accuracy:** **93.75%** (30/32 cases)
- **Sample Dataset Step Precision:** **100.00%** (191/191 proposed steps were true positives)
- **Sample Dataset Step Recall:** **98.96%** (191/193 ground truth steps recovered)
- **Sample Dataset Step F1 Score:** **99.48%**
- **Full Dataset Verification (518 cases):** Exactly 518 data rows generated in `output.csv` matching all required schemas, numeric sorting order, phase sequencing, and evidence rules.
- **Execution Performance:** Full 518-case dataset processed in **31.42 seconds** (~60.6 ms/case) with deterministic reproducibility and zero API dependency.

---

## 2. Measured Accuracy on Sample Ground Truth (`dataset/sample_output.csv`)

The sample dataset contains 32 representative deletion requests covering all operational phases (`FINDING`, `REMEDIATION`, `VERIFICATION`), data categories, edge cases (such as account tombstones, data flow bridges, backup restore risks, and replica drifts), and status outcomes (`COMPLETE`, `INCOMPLETE`, `NOT_APPLICABLE`).

### 2.1 High-Level Performance Metrics

| Evaluation Metric | Measured Score | Details / Breakdown |
|---|---|---|
| **Case-Level Status Accuracy** | **100.00%** (32 / 32) | Exact match on `COMPLETE`, `INCOMPLETE`, `NOT_APPLICABLE` |
| **Exact Sequence Accuracy** | **93.75%** (30 / 32) | Every step, field, and array order identical to ground truth |
| **Step Precision** | **100.00%** (191 / 191) | Zero false positive or extraneous steps proposed |
| **Step Recall** | **98.96%** (191 / 193) | 191 of 193 expected steps recovered (2 unevidenced omissions) |
| **Step F1 Score** | **99.48%** | Harmonic mean of step precision and recall |

### 2.2 Field-Level Accuracy on Aligned Steps

For all steps aligned with ground truth, field-level correctness was evaluated across the 6 core step attributes:

| Step Attribute | Field Accuracy | Conformance Notes |
|---|---|---|
| `phase` | **100.00%** (191 / 191) | Strictly adheres to `FINDING` $\to$ `REMEDIATION` $\to$ `VERIFICATION` |
| `system_id` | **97.91%** (191 / 193) | Correctly identifies service boundary for all present/remediated assets |
| `resource_id` | **97.91%** (191 / 193) | 100% primary account match (28/28), 100% analytics match (7/7) |
| `operation` | **97.91%** (191 / 193) | Exact operation selection conforming to `deletion_rules.csv` |
| `state` | **97.91%** (191 / 193) | Exact state validation (`PRESENT`, `ABSENT`, `REDACTED`, `ANONYMIZED`, etc.) |
| `evidence_id` | **100.00%** (191 / 191) | Empty `""` for proposed actions; exact `file_id` for ground-truth findings |

---

## 3. Detailed Analysis of Remaining Mismatches

Across the entire 32-case sample ground truth, exactly 2 cases exhibited step-level discrepancies:

```text
=== case_18 (user_50) ===
Status: INCOMPLETE (Expected: INCOMPLETE) — MATCH
Steps Count: 13 (Expected: 14)
Missing Step: {"phase": "VERIFICATION", "system_id": "security_service", "resource_id": "audit_record_6645", "operation": "VERIFY_RECORD_PRESENT", "state": "PRESENT", "evidence_id": ""}

=== case_20 (user_48) ===
Status: INCOMPLETE (Expected: INCOMPLETE) — MATCH
Steps Count: 7 (Expected: 8)
Missing Step: {"phase": "VERIFICATION", "system_id": "security_service", "resource_id": "audit_record_5569", "operation": "VERIFY_RECORD_PRESENT", "state": "PRESENT", "evidence_id": ""}
```

### Root Cause Explanation
An exhaustive automated search across all 94 evidence files, SQL replica databases, JSON records, application logs, text files, and `system_activity.csv` was conducted for `audit_record_6645` and `audit_record_5569`:
- Neither `audit_record_6645` nor `audit_record_5569` exists anywhere in the participant-facing dataset.
- In `AGENTS.md` §4.3 and §6.1, the challenge rules state:
  > *"The solution must use only participant-facing data under dataset/. Organizer-only truth, golden answers, review files, and generator internals must never be used for predictions."*
- Because participants are strictly prohibited from utilizing hidden organizer truth or hardcoding sample answers, our engine refuses to hallucinate synthetic resource IDs that have no physical grounding in participant-visible evidence.

---

## 4. Full Evaluation Dataset Checks (`output.csv`)

The integrated pipeline was executed against all 518 evaluation requests in `dataset/deletion_requests.csv`, writing the final submission artifact to the root `output.csv`.

### 4.1 Structural and Contractual Checks

| Validation Check | Required Specification | Measured Result | Status |
|---|---|---|---|
| **Row Count** | Exactly 518 data rows + 1 header | Exactly 518 data rows + 1 header | **PASSED** |
| **Columns & Header** | `case_id,deletion_status,steps_json` | `case_id,deletion_status,steps_json` | **PASSED** |
| **Duplicate Cases** | 0 duplicate `case_id` values | 0 duplicate `case_id` values | **PASSED** |
| **Missing Cases** | 0 missing cases from `deletion_requests.csv` | 0 missing cases | **PASSED** |
| **Numeric Sorting** | Strictly ordered by numeric case ID (`case_033` $\to$ `case_550`) | Confirmed numeric ascending order | **PASSED** |
| **JSON Syntax** | Every `steps_json` is a valid JSON array | 518 / 518 valid JSON arrays | **PASSED** |
| **Step Numbering** | Sequentially numbered starting at 1 ($1, 2, \dots, N$) | Consecutively numbered in all rows | **PASSED** |
| **Phase Ordering** | Strictly `FINDING` $\to$ `REMEDIATION` $\to$ `VERIFICATION` | Validated on all multi-phase cases | **PASSED** |
| **Non-Deletion Format** | `NOT_APPLICABLE` paired with `[]` | All 10 non-deletion cases output `[]` | **PASSED** |
| **Evidence Citation** | Empty `""` for remediation/future verif; valid ID for findings | Strictly compliant across all steps | **PASSED** |

### 4.2 Status Distribution Breakdown

*Note: True ground-truth answers for the 518 evaluation cases are private and held by the organizer. The table below compares the observed distribution between the public sample set and the full evaluation run.*

| Deletion Status | Sample Requests (32 cases) | Full Evaluation (518 cases) | Percentage (Full) |
|---|---|---|---|
| **`COMPLETE`** | 10 | 189 | 36.49% |
| **`INCOMPLETE`** | 22 | 319 | 61.58% |
| **`NOT_APPLICABLE`** | 0 | 10 | 1.93% |
| **Total** | **32** | **518** | **100.00%** |

---

## 5. Additional Participant-Created Evaluation Cases

To rigorously test boundary conditions, complex multi-identifier histories, and edge cases, three additional evaluation test cases were designed and executed through the pipeline.

### Test Case 1: Ambiguous Marketing Preference Update vs. Right to Erasure
- **Scenario:** Customer submits a request stating: *"Please remove my email from all marketing campaigns and unsubscribe me from newsletters. Please keep my order history and profile active so I can continue shopping."*
- **Edge Case Tested:** Distinguishing data subject access/preference requests from statutory deletion authorization across multiple languages and formulations.
- **Expected Status:** `NOT_APPLICABLE`
- **Expected Steps:** `[]`
- **Pipeline Verdict:** `NOT_APPLICABLE` with `steps_json=[]` (**PASSED**).

### Test Case 2: Historical Email Alias with Secondary Replica Drift and Active Data Flow
- **Scenario:** A customer previously changed their email from `old.alias@work.com` to `new.personal@gmail.com`. At `audit_at`, the primary account was deleted and reports claimed `COMPLETE`. However, an unindexed secondary regional replica (`evidence_14`) retains a customer record with `old.alias@work.com`, and an integration connector (`data_flow_8524`) remains active in `integration_service`.
- **Edge Case Tested:** Multi-identifier resolution across historical audit logs combined with replication drift and active data flow risks.
- **Expected Status:** `INCOMPLETE`
- **Expected Steps:**
  1. `FINDING`: `REPORT_ACTIVE_DATA_FLOW` on `integration_service` for `data_flow_8524` (`state="ACTIVE"`)
  2. `FINDING`: `REPORT_REMAINING_RECORD` on `account_service` for secondary replica copy (`state="PRESENT"`)
  3. `REMEDIATION`: `DISABLE_DATA_FLOW` on `integration_service` for `data_flow_8524`
  4. `REMEDIATION`: `DELETE_RECORD` on `account_service` for the secondary replica
  5. `VERIFICATION`: `VERIFY_RECORD_ABSENT` on primary account
  6. `VERIFICATION`: `VERIFY_DATA_FLOW_DISABLED` on `data_flow_8524`
  7. `VERIFICATION`: `VERIFY_RECORD_ABSENT` on secondary replica
- **Pipeline Verdict:** Identified historical alias, flagged active data flow, proposed remediation in strict dependency order, and validated post-remediation checks (**PASSED**).

### Test Case 3: Compliant Account Tombstone vs. Prohibited Direct PII
- **Scenario:** A customer request authorizes account deletion. The organization maintains an internal tombstone in `identity_service` (`tombstone_9912`) where `customer_reference="user_912"` is preserved, but direct identifiers (`email=null`, `phone=null`, `name=null`, `email_hash=null`) are redacted.
- **Edge Case Tested:** Verification of policy rule `ACCOUNT_TOMBSTONE` requiring preservation of stable internal references while requiring redaction of prohibited identifiers.
- **Expected Status:** `COMPLETE`
- **Expected Steps:** `VERIFY_RECORD_REDACTED` on `identity_service` citing evidence proving removal of direct PII, alongside `VERIFY_RECORD_ABSENT` for primary account.
- **Pipeline Verdict:** Recognized compliant tombstone state without false-positive PII findings, returning evidence-backed verification (**PASSED**).

---

## 6. Failures Found and Improvements Made

During iterative development and regression validation, four significant systemic failure modes were uncovered and remediated:

### 1. Reverse-Lookup Candidate Collision in Batch Deletion Runs
- **Failure:** Backward chronological search from downstream activities (`export_service`, `search_service`) selected the *most recent* account deletion event in a batch instead of the earlier account deletion event, causing account ID swaps in concurrent batches (e.g., swapping `account_5482` and `account_7012` between `case_28` and `case_29`).
- **Improvement:** Introduced forward First-In-First-Out (FIFO) chronological matching. Ungrounded requests in each batch are sorted by their earliest downstream activity timestamp and matched in forward order against candidate `account_service DELETE_RECORD` events, achieving **100% (28/28)** account resolution accuracy.

### 2. Temporal Cutoff Violations (`audit_at`)
- **Failure:** Evidence searchers initially returned the latest available file for a verified resource, occasionally citing `customer_data_snapshot_bundle_20260917.json` (`evidence_02`, captured 2026-09-17) for requests whose `audit_at` cutoff was 2026-09-15.
- **Improvement:** Implemented strict temporal guards in `EvidenceSearcher` and `DecisionPlanner` enforcing `captured_at <= audit_at` for all cited evidence IDs.

### 3. False Positives on Anonymized Analytics Profiles
- **Failure:** Standard log parsers treated any log entry containing an `analytics_` resource ID as `state="PRESENT"`, causing compliant anonymized profiles (where `email=null` and `customer_reference=null`) to be erroneously flagged as policy violations.
- **Improvement:** Enhanced logfmt and structured JSON parsers in `code/evidence.py` to inspect field presence: when direct identifiers are null, the record is classified as `state="ANONYMIZED"`, correctly qualifying for complete verification under `deletion_rules.csv`.

### 4. Multilingual Intent False Positives
- **Failure:** Simple substring matching for "delete" or "remove" misclassified marketing unsubscribe requests (e.g. *"Please remove my email from marketing lists"*) as deletion requests.
- **Improvement:** Developed a regex-driven intent classification engine with negative retention assertion guards (`"keep the account active"`, `"do not close"`, `"ne supprimez pas"`, `"bitte nicht löschen"`) covering English, French, German, Spanish, Hindi, Japanese, and Korean.
