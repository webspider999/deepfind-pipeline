"""The open full text of chosen papers, with the licence each states, from PubMed Central (NCBI E-utilities)."""
import json, sys, time
from pathlib import Path

from alz.fetch import ET, post


def main(ids, to):
    to = Path(to)
    to.mkdir(parents=True, exist_ok=True)
    want = [x.strip() for x in Path(ids).read_text().split() if x.strip()]
    got = 0
    for i in range(0, len(want), 10):
        root = ET.fromstring(post("efetch.fcgi", {"db": "pmc", "id": ",".join(x[3:] for x in want[i:i + 10]), "retmode": "xml"}).content)
        for a in root.iter("article"):
            n = next((x.text for x in a.iter("article-id") if x.get("pub-id-type") in ("pmc", "pmcid", "pmcaid")), None)
            if n:
                n = n if n.startswith("PMC") else "PMC" + n
                (to / f"{n}.xml").write_bytes(ET.tostring(a, encoding="utf-8"))
                got += 1
        print(got, "of", min(i + 10, len(want)), flush=True)
        time.sleep(1)
    (to / "log.json").write_text(json.dumps({"retrieved": time.strftime("%Y-%m-%d"), "asked": len(want), "got": got}))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
