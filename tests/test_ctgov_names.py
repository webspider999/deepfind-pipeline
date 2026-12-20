"""ctgov/names.py: what the search and the connector read beside each trial record, from its registry entry."""
from ctgov import names


def study(interventions, arms=(), mesh=()):
    return {"protocolSection": {"armsInterventionsModule": {"interventions": interventions, "armGroups": list(arms)}},
            "derivedSection": {"interventionBrowseModule": {"meshes": list(mesh)}}}


REC = {"source": {"record_id": "NCT00000001"},
       "method": {"description": "Phase 3 interventional study. Interventions: Sorafenib (drug); Placebo (drug)"}}


def test_other_names_only_for_the_records_interventions_and_only_when_they_read_as_names():
    # 20 Dec 2026: "Nexavar" listed nothing; the registry gives it as sorafenib's other name. A sham's "Single arm, sham
    # of the Exogen 4000+" is no name.
    s = study([{"name": "Sorafenib", "otherNames": ["Nexavar", "BAY 43-9006", "Single arm, sham of the device"]},
               {"name": "Placebo", "otherNames": ["sugar pill"]},
               {"name": "Bevacizumab", "otherNames": ["Avastin"]}],
              arms=[{"label": "Sorafenib 400 mg", "type": "EXPERIMENTAL", "interventionNames": ["Drug: Sorafenib"]},
                    {"label": "Placebo", "type": "PLACEBO_COMPARATOR", "interventionNames": ["Drug: Placebo"]}],
              mesh=[{"id": "D000077157", "term": "Sorafenib"}])
    d = names.entry_names(s, REC)
    assert d["interventions"] == [{"intervention": "Sorafenib", "other_names": ["BAY 43-9006", "Nexavar"]}]
    assert d["intervention_mesh"] == [{"id": "MeSH:D000077157", "term": "Sorafenib"}]
    # 20 Dec 2026 (pipeline run 50680307423): answers named arms the record does not list; the registry's arms
    assert d["arms"][1] == {"label": "Placebo", "type": "placebo comparator", "interventions": ["Placebo"]}
