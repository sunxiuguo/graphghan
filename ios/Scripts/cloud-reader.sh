#!/bin/bash
# Reads patterns with Apple's Private Cloud Compute model on a Mac and scores them (#200).
# Setup and what to expect: ios/docs/cloud-reader.md.
#
#   Scripts/cloud-reader.sh check                   build, then read one two-row page
#   Scripts/cloud-reader.sh fetch <work>            fetch the public breadth patterns and their truth
#   Scripts/cloud-reader.sh measure <work> [page|row]
#                                                   read every pattern in <work>, print the table
#   Scripts/cloud-reader.sh build [--unsigned]      only build; --unsigned is CI's compile check
#
# `measure` keeps each pattern's result and skips it next time, so a run the daily limit cuts short
# carries on where it stopped. It writes to <work>/cloud-page (or cloud-row), beside any on-device
# results in <work>, never over them.
#
# This signs for development on this Mac only. It may create an Apple Development certificate and
# registers the Mac and the CloudReader App ID with the team. It never touches the iPhone app's App
# ID, its profiles, or a Distribution certificate.
#
# Tests set CLOUD_READER_BIN to a stand-in for the built tool.
set -euo pipefail
IOS="$(cd "$(dirname "$0")/.." && pwd)"
ROOT="$(cd "$IOS/.." && pwd)"
HERE="$IOS/Scripts/cloud-reader"
BREADTH="$IOS/Packages/ProseReader/Scripts/breadth"
CRAIGH="$ROOT/fixtures/import/craigh-na-dun-final-sc.pdf"
DATA="$IOS/build/CloudReaderData"
APP="$DATA/Build/Products/Debug/CloudReader.app"
ENTITLEMENT="com.apple.developer.private-cloud-compute"
BIN="${CLOUD_READER_BIN:-$APP/Contents/MacOS/CloudReader}"

die() { echo "error: $*" >&2; exit 1; }
usage() { sed -n '5,10p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 2; }

preflight() {
    local xcode macos
    xcode="$(xcodebuild -version 2>/dev/null | awk '/^Xcode/ {print $2}')"
    [ -n "$xcode" ] || die "xcodebuild did not answer; install Xcode 27 and select it with xcode-select."
    [ "${xcode%%.*}" -ge 27 ] || die "Xcode $xcode is selected; the cloud model needs Xcode 27 or later."
    macos="$(sw_vers -productVersion)"
    [ "${macos%%.*}" -ge 27 ] || die "this Mac runs macOS $macos; the cloud model needs macOS 27 or later."
}

build() {
    local sign
    if [ "${1:-}" = "--unsigned" ]; then
        sign=(CODE_SIGNING_ALLOWED=NO)
    else
        preflight
        sign=(-allowProvisioningUpdates -allowProvisioningDeviceRegistration)
    fi
    cd "$IOS"
    if command -v xcodegen >/dev/null; then
        xcodegen generate --quiet --spec "$HERE/project.yml"
    else
        mise exec -- xcodegen generate --quiet --spec "$HERE/project.yml"
    fi
    if ! xcodebuild build -quiet -project "$HERE/CloudReader.xcodeproj" -scheme CloudReader \
        -configuration Debug -destination 'platform=macOS' -derivedDataPath "$DATA" "${sign[@]}"; then
        [ "${1:-}" = "--unsigned" ] || cat >&2 <<EOM

If the error is about signing in or a team: Xcode > Settings > Accounts, add the Apple Account
that owns the developer membership, then run this again.
If it says the entitlement was not found or could not be included in the profile,
$ENTITLEMENT is probably not turned on for this App ID yet.
At developer.apple.com, under Certificates, Identifiers & Profiles > Identifiers, open
com.tylervick.graphghan.cloudreader (register it as an explicit App ID if it is missing), then under
Capabilities, turn on "Access to models on Private Cloud Compute", save, and run this again.
EOM
        exit 1
    fi
    [ "${1:-}" = "--unsigned" ] && return 0
    # Without the entitlement in the signature the framework stops the tool at launch.
    case "$(codesign -d --entitlements - "$APP" 2>/dev/null)" in
        *"$ENTITLEMENT"*) ;;
        *) die "the build succeeded but its signature lacks $ENTITLEMENT." ;;
    esac
}

ensure_built() { [ -n "${CLOUD_READER_BIN:-}" ] || build; }

check() {
    local tmp
    tmp="$(mktemp -d)"
    mkdir "$tmp/page"
    printf '%s\n' 'Two-row check' 'Colours: A = Cream, B = Rose' \
        'Row 1 (RS): 8 A, 14 B, 8 A' 'Row 2 (WS): 10 B, 10 A, 10 B' > "$tmp/page/p01.txt"
    if ! "$BIN" "$tmp/page" --model cloud --batch page --out "$tmp/out.json" 2> "$tmp/log"; then
        cat "$tmp/log" >&2
        rm -rf "${tmp:?}"
        die "the reader stopped. If it says the model is unavailable, turn on Apple Intelligence in System Settings."
    fi
    if ! python3 "$HERE/result.py" check "$tmp/out.json"; then
        rm -rf "${tmp:?}"
        exit 1
    fi
    rm -rf "${tmp:?}"
}

fetch() {
    local work="$1" id rest
    mkdir -p "$work/truth"
    work="$(cd "$work" && pwd)"
    # Through bash: fetch.sh names a variable `status`, which its own #!/bin/zsh keeps read-only.
    bash "$BREADTH/fetch.sh" "$work" || echo "some pages did not come; carrying on with the rest" >&2
    # One at a time, so a page that has changed since costs its own truth and not everybody's. The
    # script also exits non-zero over a row of odd width, having written the file all the same.
    while IFS=$'\t' read -r id rest; do
        [ -s "$work/$id/p01.txt" ] || continue
        (cd "$ROOT" && uv run python "$BREADTH/truth.py" "$work" "$id") </dev/null || true
        [ -s "$work/truth/$id.json" ] || echo "no truth for $id: the page no longer parses" >&2
    done < "$BREADTH/sources.tsv"
}

# Reads one pattern into $OUT/<id>.json. Written beside it first, so a run that is stopped or
# refused leaves nothing that the next run would skip or the table would score.
read_one() { # id, input
    local id="$1" input="$2" part="$OUT/$1.part" started why
    if [ -s "$OUT/$id.json" ]; then echo "have  $id" >&2; return 0; fi
    # Built and checked only once something is missing, so a finished run can print its scores again
    # without asking Apple for anything, even on a day the limit is used up.
    if [ -z "$CHECKED" ]; then ensure_built; check; CHECKED=yes; fi
    started="$(date +%s)"
    if ! "$BIN" "$input" --model cloud --batch "$BATCH" --out "$part" </dev/null 2> "$OUT/$id.log"; then
        cat "$OUT/$id.log" >&2
        rm -f "$part"
        die "the reader stopped on $id."
    fi
    if why="$(python3 "$HERE/result.py" refused "$part")"; then
        rm -f "$part"
        die "Apple turned $id away: $why. What is read so far is kept; run the same command again later."
    fi
    echo "$(( $(date +%s) - started ))" > "$OUT/$id.seconds"  # one a pattern: a reread replaces it
    mv "$part" "$OUT/$id.json"
    echo "read  $id" >&2
}

measure() {
    local work="$1" dir id
    BATCH="${2:-page}"
    case "$BATCH" in page|row) ;; *) usage ;; esac
    [ -d "$work/truth" ] || die "$work has no truth folder; run '$0 fetch $work' first."
    work="$(cd "$work" && pwd)"
    OUT="$work/cloud-$BATCH"
    mkdir -p "$OUT"
    ln -sfn ../truth "$OUT/truth"  # table.py looks for the truth beside the results
    CHECKED=""
    for dir in "$work"/*/; do
        id="$(basename "$dir")"
        [ -s "$dir/p01.txt" ] || continue
        read_one "$id" "$dir"
    done
    read_one craigh "$CRAIGH"
    cd "$ROOT"
    uv run python "$BREADTH/table.py" "$OUT" | tee "$OUT/table.md"
    awk -F'|' '$4 + 0 > 0 { rows += $4; exact += $5 } END { printf "\nBreadth: %d of %d rows exact\n", exact, rows }' "$OUT/table.md"
    # score.py holds its input to the importer's rules, which refuse a row the reader failed on. Here
    # such a row is a missing one, so it is left out of the copy that is scored, and counted.
    python3 "$HERE/result.py" scorable "$OUT/craigh.json" > "$OUT/craigh.scored"
    uv run python "$IOS/Packages/ProseReader/Scripts/score.py" "$OUT/craigh.scored" craigh | sed -n 1p
    cat "$OUT"/*.seconds | awk '{ s += $1 } END { printf "Reading time: %d s over %d patterns\n", s, NR }'
}

case "${1:-}" in
    build) build "${2:-}" ;;
    check) ensure_built; check ;;
    fetch) [ $# -eq 2 ] || usage; fetch "$2" ;;
    measure) [ $# -ge 2 ] || usage; measure "$2" "${3:-}" ;;
    *) usage ;;
esac
