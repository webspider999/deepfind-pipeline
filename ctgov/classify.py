"""Classify each trial's stop reason with the Open Targets classifier.

  python -m ctgov.classify --studies work/studies.jsonl --out work/labels.jsonl

Writes one line per trial: {"nct", "labels", "scores"} and a model card
(work/labels.model.json) with the model name, its exact revision, its label set
and how labels were chosen. Labels below the threshold are not assigned: a trial
with no confident label gets an empty list and is skipped by the mapper, never
given a guessed reason.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

MODELS = ["opentargets/clinical_trial_stop_reasons", "opentargets/stop_reasons_classificator_multi_label"]


def load(model_id: str | None):
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
    tried = [model_id] if model_id else MODELS
    last = None
    for mid in tried:
        try:
            tok = AutoTokenizer.from_pretrained(mid)
            model = AutoModelForSequenceClassification.from_pretrained(mid)
            return mid, tok, model
        except Exception as exc:  # try the next published name
            last = exc
            print(f"could not load {mid}: {exc}", file=sys.stderr)
    raise RuntimeError(f"no classifier could be loaded: {last}")


def revision(model_id: str) -> str:
    try:
        from huggingface_hub import model_info
        return model_info(model_id).sha or "unknown"
    except Exception:
        return "unknown"


def main(argv=None) -> int:
    import torch

    ap = argparse.ArgumentParser()
    ap.add_argument("--studies", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--model", default=None)
    ap.add_argument("--threshold", type=float, default=0.5)
    ap.add_argument("--batch", type=int, default=32)
    a = ap.parse_args(argv)

    mid, tok, model = load(a.model)
    model.eval()
    id2label = {int(k): v for k, v in model.config.id2label.items()}
    multi = model.config.problem_type == "multi_label_classification" or len(id2label) > 1 and \
        getattr(model.config, "problem_type", None) is None and "multi" in mid
    card = {"model": mid, "revision": revision(mid), "problem_type": model.config.problem_type,
            "multi_label": multi, "threshold": a.threshold, "labels": [id2label[i] for i in sorted(id2label)]}

    rows = []
    for line in Path(a.studies).read_text(encoding="utf-8").splitlines():
        s = json.loads(line)
        ps = s.get("protocolSection") or {}
        why = ((ps.get("statusModule") or {}).get("whyStopped") or "").strip()
        nct = (ps.get("identificationModule") or {}).get("nctId")
        if nct and why:
            rows.append((nct, why))

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f, torch.no_grad():
        for i in range(0, len(rows), a.batch):
            chunk = rows[i:i + a.batch]
            enc = tok([w for _, w in chunk], padding=True, truncation=True, max_length=128, return_tensors="pt")
            logits = model(**enc).logits
            probs = torch.sigmoid(logits) if multi else torch.softmax(logits, dim=-1)
            for (nct, _), p in zip(chunk, probs.tolist()):
                scores = {id2label[j]: round(v, 4) for j, v in enumerate(p)}
                if multi:
                    labels = [id2label[j] for j, v in enumerate(p) if v >= a.threshold]
                else:
                    j = max(range(len(p)), key=p.__getitem__)
                    labels = [id2label[j]] if p[j] >= a.threshold else []
                f.write(json.dumps({"nct": nct, "labels": labels, "scores": scores}) + "\n")
            print(f"classified {min(i + a.batch, len(rows))} of {len(rows)}", file=sys.stderr)
    out.with_suffix(".model.json").write_text(json.dumps(card, indent=2) + "\n")
    print(json.dumps({k: card[k] for k in ("model", "revision", "problem_type", "multi_label")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
