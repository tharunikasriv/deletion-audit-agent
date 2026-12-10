"""
Evaluation Runner Entry Point.

Executes validation against public ground truth dataset/sample_output.csv.
"""

import os
import sys

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from code.main import run_pipeline, evaluate_predictions


def main():
    sample_reqs = os.path.join(REPO_ROOT, "dataset", "sample_deletion_requests.csv")
    sample_out = os.path.join(REPO_ROOT, "dataset", "sample_output.csv")
    pred_out = os.path.join(REPO_ROOT, "sample_prediction.csv")

    print("[Evaluation] Running sample evaluation against dataset/sample_output.csv...")
    run_pipeline(sample_reqs, pred_out, verbose=False)
    evaluate_predictions(pred_out, sample_out)


if __name__ == "__main__":
    main()
