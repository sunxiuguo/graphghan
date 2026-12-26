"""What cloud-reader.sh needs to know about one prosereader output.

usage: python3 result.py refused <prose.json>   prints why and exits 0 when Apple turned a request away
       python3 result.py check <prose.json>     compares the output with the two rows of the check page
"""

import json
import re
import sys

# The daily limit, a rate limit (ProseReader reports that one as "the on-device model is busy",
# whichever model it asked), or no connection: run again later, and do not score what came back.
REFUSED = re.compile(r"quota ?limit|rate ?limited|model is busy|network|not connected|offline", re.I)

# The rows of the page `cloud-reader.sh check` writes, as stitch counts.
CHECK = {1: [8, 14, 8], 2: [10, 10, 10]}


def errors(doc: dict) -> list[str]:
    rows = [r["error"] for r in doc.get("written_rows", []) if r.get("error")]
    # A front-matter page that could not be read is a note, not a row; the other notes are not errors.
    return rows + [n for n in doc.get("uncertain", []) if "of the front matter:" in n]


def main() -> None:
    what, path = sys.argv[1], sys.argv[2]
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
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
