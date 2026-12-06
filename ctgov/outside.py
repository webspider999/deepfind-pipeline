"""Mapper 0.13 (round 5, 6 Dec 2026): the stop of a record counting against its claim read across the registry's other
entries, as format 0.1.3 lets DeepFind's named rules do. The definition is the known-problem class's own
(`review/known_problems.py`, `outside_evidence`), so the mapper and the class can never disagree: a record the mapper
reads as resting on evidence from outside the trial is unclear, and one it does not is listed when the class finds it.
"""
import importlib.util
import os

_KP = None


def _kp():
    global _KP
    if _KP is None:
        p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "review", "known_problems.py")
        spec = importlib.util.spec_from_file_location("known_problems", p)
        _KP = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_KP)
    return _KP


class Outside:
    """Built once over every fetched registry entry of a run ({NCT: study})."""
    def __init__(self, studies: dict):
        self.ctx = _kp().Ctx(studies)

    def evidence(self, record: dict):
        # mapper 0.13.1 (A-93): only what the stop's own reason names; the registry's other entries are never read as the
        # evidence (0.13 did, and 14 of the 47 issued records it moved rested on their own data)
        return _kp().stated_outside(record, self.ctx.studies.get(record["source"]["record_id"]))
