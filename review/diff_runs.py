"""Compare two decrypted ClinicalTrials.gov runs trial by trial (the same as `review/diff.py --runs`).

  python -I review/diff_runs.py <old run dir> <new run dir> [--summaries]

A full run must change exactly what the local re-map of the fetched trials predicted; anything else is a finding.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))      # run with -I, which leaves the script's folder out
from diff import main  # noqa: E402

if __name__ == "__main__":
    sys.argv.insert(1, "--runs")
    main()
