#!/bin/bash
# Hermetic tests for cloud-reader.sh: CLOUD_READER_BIN points at a stand-in for the built tool and
# `uv` at a shim that runs the scoring scripts with the system Python, so nothing here builds,
# signs, installs or asks a model anything.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "${TMP:?}"' EXIT
fail() { echo "FAIL: $1" >&2; exit 1; }
pass() { echo "ok - $1"; }

mkdir "$TMP/bin"
# `uv run python X` -> `python3 X`; Craigh na Dun's scorer needs the package, so it gets a canned line.
cat > "$TMP/bin/uv" <<'STUB'
#!/bin/bash
shift 2
case "$*" in *" craigh") cp "$2" "$STUB_DIR/scored"; echo "craigh: truth 184 rows; exact 184"; echo "more"; exit 0 ;; esac
exec python3 "$@"
STUB
# The reader: logs the pattern it was asked for and answers with $STUB_DIR/<name>.json, if there is one.
cat > "$TMP/reader" <<'STUB'
#!/bin/bash
name="$(basename "$1")"; out=""
while [ $# -gt 0 ]; do [ "$1" = "--out" ] && out="$2"; shift; done
echo "$name" >> "$STUB_DIR/asked"
[ -f "$STUB_DIR/$name.json" ] || { echo "no answer for $name" >&2; exit 1; }
cp "$STUB_DIR/$name.json" "$out"
STUB
chmod +x "$TMP/bin/uv" "$TMP/reader"
export STUB_DIR="$TMP/answers"
mkdir "$STUB_DIR"

GOOD='{"written_rows":[{"row":1,"runs":[["A",8],["B",14],["A",8]]},{"row":2,"runs":[["B",10],["A",10],["B",10]]}]}'
QUOTA='{"written_rows":[{"row":0,"runs":[],"error":"quotaLimitReached(FoundationModels.Context())"}]}'
FRONT='{"uncertain":["page 1 of the front matter: the on-device model is busy"],"written_rows":[{"row":1,"runs":[["A",8]]}]}'
# What the framework really said on the MacBook (2026-12-27), once a run had made some 320 requests.
REACHED='{"written_rows":[{"row":1,"runs":[["A",8]]},{"row":0,"runs":[],"error":"Usage quota reached (userDeviceRateLimit)"}]}'
OTHER='{"written_rows":[{"row":0,"runs":[],"error":"exceededContextWindowSize"}]}'
answer() { printf '%s' "$2" > "$STUB_DIR/$1.json"; }
run() { PATH="$TMP/bin:$PATH" CLOUD_READER_BIN="$TMP/reader" "$HERE/cloud-reader.sh" "$@" 2>&1; }

answer page "$GOOD"
answer craigh-na-dun-final-sc.pdf "$GOOD"
out="$(run check)" || fail "a right answer should pass the check: $out"
pass "check passes when both rows come back"

answer page "$OTHER"
if out="$(run check)"; then fail "an error should fail the check: $out"; fi
grep -q exceededContextWindowSize <<<"$out" || fail "the check should show the model's error: $out"
pass "check fails and shows the model's own error"
answer page "$GOOD"

# Two patterns from the real source list, so table.py knows them.
W="$TMP/work"
mkdir -p "$W/truth" "$W/tc-daisy" "$W/tc-hearts"
for id in tc-daisy tc-hearts; do echo "Row 1" > "$W/$id/p01.txt"; echo "$GOOD" > "$W/truth/$id.json"; done
echo "on-device" > "$W/tc-daisy.json"
answer tc-daisy "$GOOD"
answer tc-hearts "$QUOTA"
if out="$(run measure "$W")"; then fail "a refused pattern should stop the run: $out"; fi
grep -q 'turned tc-hearts away: quotaLimitReached' <<<"$out" || fail "the refusal should be named: $out"
[ -s "$W/cloud-page/tc-daisy.json" ] || fail "the pattern read before the refusal should be kept"
[ ! -e "$W/cloud-page/tc-hearts.json" ] || fail "a refused pattern must not be kept as a result"
pass "the daily limit stops the run and keeps what was read"

answer tc-hearts "$REACHED"
if out="$(run measure "$W")"; then fail "a quota reached partway through a pattern should stop the run: $out"; fi
grep -q 'turned tc-hearts away: Usage quota reached' <<<"$out" || fail "the refusal should be named: $out"
[ ! -e "$W/cloud-page/tc-hearts.json" ] || fail "a pattern refused partway must not be kept as a result"
pass "a quota reached partway through a pattern stops the run too"

answer tc-hearts "$FRONT"
if out="$(run measure "$W")"; then fail "a busy front-matter read should stop the run: $out"; fi
pass "a refusal while reading the front matter stops the run too"

# The next day: only what is missing is asked for.
answer tc-hearts "$GOOD"
: > "$STUB_DIR/asked"
out="$(run measure "$W")" || fail "the resumed run should finish: $out"
if grep -q tc-daisy "$STUB_DIR/asked"; then fail "a pattern already read was asked for again"; fi
grep -q 'Breadth: 4 of 4 rows exact' <<<"$out" || fail "wrong total: $out"
grep -q 'craigh: truth 184' <<<"$out" || fail "Craigh na Dun was not scored: $out"
[ "$(cat "$W/tc-daisy.json")" = "on-device" ] || fail "the on-device result was overwritten"
pass "a second run reads only what is missing, totals the table and leaves on-device results alone"

# A finished run is scored again without a request, not even the check's.
: > "$STUB_DIR/asked"
rm "$STUB_DIR/page.json"
out="$(run measure "$W")" || fail "a finished run should score without the model: $out"
[ ! -s "$STUB_DIR/asked" ] || fail "a finished run asked the model for $(cat "$STUB_DIR/asked")"
answer page "$GOOD"
pass "a finished run is scored again without asking the model"

# Read again after its result is deleted, a pattern is still timed once.
rm "$W/cloud-page/tc-daisy.json"
out="$(run measure "$W")" || fail "a reread should work: $out"
grep -q 'over 3 patterns' <<<"$out" || fail "a reread pattern was counted twice: $out"
pass "a pattern read again replaces its time"

# Craigh na Dun's scorer refuses a document with a failed row, so it must not be handed one.
rm "$W/cloud-page/craigh.json"
answer craigh-na-dun-final-sc.pdf '{"schema":"graphghan-import/1","palette":[{"code":"?"}],"written_rows":[{"row":0,"runs":[],"error":"exceededContextWindowSize"},{"row":2,"runs":[["A",189]]}]}'
out="$(run measure "$W")" || fail "a failed row should not stop the scoring: $out"
grep -q '1 of 2 rows could not be scored' <<<"$out" || fail "the dropped row was not reported: $out"
[ "$(python3 -c 'import json,sys; print([r["row"] for r in json.load(open(sys.argv[1]))["written_rows"]])' "$STUB_DIR/scored")" = "[2]" ] \
    || fail "the scorer was handed the failed row"
answer craigh-na-dun-final-sc.pdf "$GOOD"
pass "a row the reader failed on is counted as missing, not fatal"

# An error that is the pattern's own is a score, not a reason to stop.
W2="$TMP/work2"
mkdir -p "$W2/truth" "$W2/tc-daisy"
echo "Row 1" > "$W2/tc-daisy/p01.txt"; echo "$GOOD" > "$W2/truth/tc-daisy.json"
answer tc-daisy "$OTHER"
out="$(run measure "$W2")" || fail "one pattern's own error should not stop the run: $out"
grep -q 'Breadth: 0 of 2 rows exact' <<<"$out" || fail "the failed pattern should score zero: $out"
pass "a pattern the model cannot read is scored, not fatal"

if out="$(run measure "$TMP/bin")"; then fail "a folder with no truth should be refused: $out"; fi
grep -q "fetch" <<<"$out" || fail "the message should name the fetch step: $out"
pass "measure without fetched patterns says to fetch them"
