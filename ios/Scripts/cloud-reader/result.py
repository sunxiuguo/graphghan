"""What cloud-reader.sh needs to know about one prosereader output.

usage: python3 result.py refused <prose.json>   prints why and exits 0 when Apple turned a request away
       python3 result.py check <prose.json>     compares the output with the two rows of the check page
       python3 result.py scorable <prose.json>  prints the document with only the rows score.py accepts
"""

import json
import re
import sys

# The usage limit ("quotaLimitReached", or "Usage quota reached (userDeviceRateLimit)"), a rate limit
# (ProseReader reports that one as "the on-device model is busy", whichever model it asked), or no
# connection: run again later, and do not score what came back.
REFUSED = re.compile(
    r"quota ?(?:limit|reached)|rate ?limit|model is busy|network|not connected|offline", re.I
)

# The rows of the page `cloud-reader.sh check` writes, as stitch counts.
CHECK = {1: [8, 14, 8], 2: [10, 10, 10]}


def errors(doc: dict) -> list[str]:
    rows = [r["error"] for r in doc.get("written_rows", []) if r.get("error")]
    # A front-matter page that could not be read is a note, not a row; the other notes are not errors.
    return rows + [n for n in doc.get("uncertain", []) if "of the front matter:" in n]


def scorable(row: dict) -> bool:
    """A row the importer's own checks (graphghan.prose.check_prose) would let through."""
    return (
        not row.get("error")
        and row.get("row", 0) >= 1
        and bool(row.get("runs"))
        and all(re.fullmatch(r"[A-Za-z]{1,3}", str(code)) and n >= 1 for code, n in row["runs"])
    )


def main() -> None:
    what, path = sys.argv[1], sys.argv[2]
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    if what == "scorable":
        rows = doc.get("written_rows", [])
        keep = [r for r in rows if scorable(r)]
        if len(keep) < len(rows):
            print(f"{len(rows) - len(keep)} of {len(rows)} rows could not be scored", file=sys.stderr)
        # Only what is scored: a flaw in the key the model read is not a reason to score nothing.
        json.dump({"schema": doc.get("schema"), "written_rows": keep}, sys.stdout)
        return
    failed = errors(doc)
    if what == "refused":
        hit = next((e for e in failed if REFUSED.search(e)), None)
        if hit is None:
            sys.exit(1)
        print(hit)
        return
    if failed:
        sys.exit(f"the cloud model answered with an error: {failed[0]}")
    got = {r["row"]: [n for _, n in r["runs"]] for r in doc.get("written_rows", [])}
    if got != CHECK:
        sys.exit(f"the cloud model answered, but misread the check page: got {got}, want {CHECK}")
    print("ok - the cloud model answered and read both check rows")


if __name__ == "__main__":
    main()
