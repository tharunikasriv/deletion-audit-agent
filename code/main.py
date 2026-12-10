#!/usr/bin/env python3
"""
Ghost Data Still Exists - AI-Powered Deletion-Audit Agent
Main Pipeline Entry Point

Usage:
    python3 code/main.py [--input INPUT_CSV] [--output OUTPUT_CSV] [--dataset-dir DATASET_DIR] [--validate EXPECTED_CSV]

Defaults:
    --input:       dataset/deletion_requests.csv
    --output:      output.csv
    --dataset-dir: dataset
"""

import argparse
import csv
import json
import os
import sys
import time
from typing import Dict, List, Optional, Tuple, Any, Set

# Ensure repository root and code directory are both on sys.path
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)
CODE_DIR = os.path.dirname(os.path.abspath(__file__))
if CODE_DIR not in sys.path:
    sys.path.insert(0, CODE_DIR)

try:
    from identity import IdentityResolver
    from evidence import EvidenceSearcher
    from planner import DecisionPlanner
except ImportError:
    from code.identity import IdentityResolver
    from code.evidence import EvidenceSearcher
    from code.planner import DecisionPlanner


def run_pipeline(
    input_path: str,
    output_path: str,
    dataset_dir: str = "dataset",
    verbose: bool = True,
) -> List[Dict[str, Any]]:
    """
    Executes the deletion audit pipeline:
    1. Loads identity resolver and indexes evidence searcher
    2. Instantiates decision planner
    3. Processes all requests from input_path
    4. Writes output_path in format: case_id,deletion_status,steps_json
    5. Returns the processed records
    """
    start_time = time.time()
    if verbose:
        print(f"[Pipeline] Initializing deletion audit pipeline...")
        print(f"[Pipeline] Dataset directory: {dataset_dir}")
        print(f"[Pipeline] Input requests:   {input_path}")
        print(f"[Pipeline] Output destination:{output_path}")

    # 1. Initialize components
    resolver = IdentityResolver(dataset_dir=dataset_dir).load()
    searcher = EvidenceSearcher(dataset_dir=dataset_dir, resolver=resolver).index_all()
    planner = DecisionPlanner(resolver=resolver, searcher=searcher, dataset_dir=dataset_dir)

    # 2. Read input requests
    if not os.path.exists(input_path):
        raise FileNotFoundError(f"Input file not found: {input_path}")

    requests: List[Dict[str, str]] = []
    with open(input_path, "r", encoding="utf-8", errors="ignore") as f:
        reader = csv.DictReader(f)
        for row in reader:
            requests.append(row)

    if verbose:
        print(f"[Pipeline] Loaded {len(requests)} requests to process.")

    # Sort requests by case_id numerically to ensure strict canonical order
    def case_sort_key(req: Dict[str, str]) -> Tuple[int, str]:
        cid = req.get("case_id", "")
        parts = cid.split("_")
        if len(parts) == 2 and parts[1].isdigit():
            return (int(parts[1]), cid)
        return (999999, cid)

    requests.sort(key=case_sort_key)

    # 3. Process requests
    planner.prepare_workflow_resources(requests)
    results: List[Dict[str, Any]] = []
    status_counts = {"COMPLETE": 0, "INCOMPLETE": 0, "NOT_APPLICABLE": 0}

    for req in requests:
        case_id = req.get("case_id", "")
        status, steps = planner.plan_case(req)
        status_counts[status] = status_counts.get(status, 0) + 1

        results.append({
            "case_id": case_id,
            "deletion_status": status,
            "steps_json": json.dumps(steps, separators=(",", ":")),
            "steps": steps,
        })

    # 4. Write output CSV with exact columns: case_id,deletion_status,steps_json
    output_dir = os.path.dirname(os.path.abspath(output_path))
    if output_dir and not os.path.exists(output_dir):
        os.makedirs(output_dir, exist_ok=True)

    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["case_id", "deletion_status", "steps_json"])
        for r in results:
            writer.writerow([r["case_id"], r["deletion_status"], r["steps_json"]])

    elapsed = time.time() - start_time
    if verbose:
        print(f"[Pipeline] Completed processing {len(results)} cases in {elapsed:.2f}s.")
        print(f"[Pipeline] Status breakdown: COMPLETE={status_counts.get('COMPLETE', 0)}, "
              f"INCOMPLETE={status_counts.get('INCOMPLETE', 0)}, "
              f"NOT_APPLICABLE={status_counts.get('NOT_APPLICABLE', 0)}")
        print(f"[Pipeline] Wrote output to {output_path}")

    return results


def evaluate_predictions(
    predicted_path: str,
    ground_truth_path: str,
    verbose: bool = True
) -> Dict[str, Any]:
    """
    Compares predicted output against ground truth CSV (e.g. dataset/sample_output.csv).
    Computes:
    - Case-level deletion-status accuracy
    - Exact sequence accuracy (100% identical steps and order)
    - Step-level precision, recall, and F1
    - Field-level accuracy (phase, system, resource, operation, state, evidence)
    - Detailed breakdown of mismatches
    """
    with open(predicted_path, "r", encoding="utf-8") as f:
        pred_rows = {row["case_id"]: row for row in csv.DictReader(f)}

    with open(ground_truth_path, "r", encoding="utf-8") as f:
        truth_rows = {row["case_id"]: row for row in csv.DictReader(f)}

    total_cases = len(truth_rows)
    correct_statuses = 0
    exact_sequences = 0

    total_pred_steps = 0
    total_truth_steps = 0
    total_matched_steps = 0

    # Field match counters among matched or positionally aligned steps
    field_counts = {"phase": [0, 0], "system_id": [0, 0], "resource_id": [0, 0],
                    "operation": [0, 0], "state": [0, 0], "evidence_id": [0, 0]}

    mismatches: List[Dict[str, Any]] = []

    for cid, truth_row in truth_rows.items():
        pred_row = pred_rows.get(cid)
        if not pred_row:
            mismatches.append({
                "case_id": cid,
                "error": "Missing from predictions",
            })
            continue

        truth_status = truth_row["deletion_status"]
        pred_status = pred_row["deletion_status"]
        truth_steps = json.loads(truth_row.get("steps_json", "[]"))
        pred_steps = json.loads(pred_row.get("steps_json", "[]"))

        status_ok = (pred_status == truth_status)
        if status_ok:
            correct_statuses += 1

        exact_ok = (status_ok and pred_steps == truth_steps)
        if exact_ok:
            exact_sequences += 1
        else:
            mismatches.append({
                "case_id": cid,
                "status_match": status_ok,
                "expected_status": truth_status,
                "predicted_status": pred_status,
                "expected_steps_count": len(truth_steps),
                "predicted_steps_count": len(pred_steps),
                "expected_steps": truth_steps,
                "predicted_steps": pred_steps,
            })

        # Step-level set matching
        def step_tuple(s: Dict[str, Any]) -> Tuple:
            return (
                s.get("phase"),
                s.get("system_id"),
                s.get("resource_id"),
                s.get("operation"),
                s.get("state"),
                s.get("evidence_id"),
            )

        truth_tuples = [step_tuple(s) for s in truth_steps]
        pred_tuples = [step_tuple(s) for s in pred_steps]

        total_truth_steps += len(truth_tuples)
        total_pred_steps += len(pred_tuples)

        # Count matched tuples
        rem_pred = list(pred_tuples)
        for t in truth_tuples:
            if t in rem_pred:
                total_matched_steps += 1
                rem_pred.remove(t)

        # Positional field accuracy (up to min length)
        min_len = min(len(truth_steps), len(pred_steps))
        for i in range(min_len):
            for field in field_counts:
                field_counts[field][1] += 1
                if truth_steps[i].get(field) == pred_steps[i].get(field):
                    field_counts[field][0] += 1

    status_accuracy = correct_statuses / total_cases if total_cases > 0 else 0.0
    sequence_accuracy = exact_sequences / total_cases if total_cases > 0 else 0.0
    step_precision = total_matched_steps / total_pred_steps if total_pred_steps > 0 else 0.0
    step_recall = total_matched_steps / total_truth_steps if total_truth_steps > 0 else 0.0
    step_f1 = (2 * step_precision * step_recall / (step_precision + step_recall)
               if (step_precision + step_recall) > 0 else 0.0)

    field_accuracies = {
        k: (v[0] / v[1] if v[1] > 0 else 0.0)
        for k, v in field_counts.items()
    }

    report = {
        "total_cases": total_cases,
        "correct_statuses": correct_statuses,
        "status_accuracy": status_accuracy,
        "exact_sequences": exact_sequences,
        "sequence_accuracy": sequence_accuracy,
        "total_truth_steps": total_truth_steps,
        "total_pred_steps": total_pred_steps,
        "total_matched_steps": total_matched_steps,
        "step_precision": step_precision,
        "step_recall": step_recall,
        "step_f1": step_f1,
        "field_accuracies": field_accuracies,
        "mismatches": mismatches,
    }

    if verbose:
        print("\n" + "=" * 60)
        print("          EVALUATION REPORT vs GROUND TRUTH")
        print("=" * 60)
        print(f"Total Cases:              {total_cases}")
        print(f"Status Accuracy:          {correct_statuses}/{total_cases} ({status_accuracy * 100:.2f}%)")
        print(f"Exact Sequence Accuracy:  {exact_sequences}/{total_cases} ({sequence_accuracy * 100:.2f}%)")
        print(f"Step Precision:           {total_matched_steps}/{total_pred_steps} ({step_precision * 100:.2f}%)")
        print(f"Step Recall:              {total_matched_steps}/{total_truth_steps} ({step_recall * 100:.2f}%)")
        print(f"Step F1 Score:            {step_f1 * 100:.2f}%")
        print("-" * 60)
        print("Field-Level Accuracies (aligned steps):")
        for field, acc in field_accuracies.items():
            print(f"  - {field:<15}: {acc * 100:.2f}%")
        print("-" * 60)
        print(f"Total Mismatches:         {len(mismatches)}")
        print("=" * 60 + "\n")

    return report


def main():
    parser = argparse.ArgumentParser(
        description="Ghost Data Still Exists: AI-powered deletion-audit agent."
    )
    parser.add_argument(
        "--input", "-i",
        default="dataset/deletion_requests.csv",
        help="Path to input deletion requests CSV (default: dataset/deletion_requests.csv)"
    )
    parser.add_argument(
        "--output", "-o",
        default="output.csv",
        help="Path to output CSV destination (default: output.csv)"
    )
    parser.add_argument(
        "--dataset-dir", "-d",
        default="dataset",
        help="Directory containing dataset files (default: dataset)"
    )
    parser.add_argument(
        "--validate", "-v",
        metavar="GROUND_TRUTH_CSV",
        nargs="?",
        const="dataset/sample_output.csv",
        default=None,
        help="Validate output against ground truth CSV (default if flag passed: dataset/sample_output.csv)"
    )

    args = parser.parse_args()

    # Run the pipeline
    run_pipeline(
        input_path=args.input,
        output_path=args.output,
        dataset_dir=args.dataset_dir,
        verbose=True,
    )

    # Optional validation
    if args.validate:
        evaluate_predictions(
            predicted_path=args.output,
            ground_truth_path=args.validate,
            verbose=True,
        )


if __name__ == "__main__":
    main()
