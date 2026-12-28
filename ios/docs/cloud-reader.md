# Measuring the Private Cloud Compute reader

`Scripts/cloud-reader.sh` reads crochet patterns with Apple's Private Cloud Compute model and scores
them the way the on-device model was scored (#200, import spec §9). It builds `prosereader`, the
existing Mac tool, into a small signed Mac app, because the entitlement the cloud model needs only
works with a provisioning profile and a bare command-line binary cannot carry one. Nothing here
ships: the tool has its own bundle id, `com.tylervick.graphghan.cloudreader`, and the iPhone app,
its App ID and its release profiles are untouched.

Run it on the MacBook. The Mac mini works too, but it is slower and is the release host.

## What the Mac needs

| | How to check |
|---|---|
| macOS 27 and Xcode 27 or later | `sw_vers -productVersion`, `xcodebuild -version`; the script checks both and stops |
| Apple Intelligence turned on | System Settings > Apple Intelligence & Siri |
| Xcode signed in to the developer account | Xcode > Settings > Accounts shows the team "Tyler Vick" |
| Private Cloud Compute on the test app's App ID | developer.apple.com > Identifiers > `com.tylervick.graphghan.cloudreader` > Capabilities; see below |
| The repo's tools | `mise trust && mise install` at the root, then the same in `ios/`; `mise run setup` is not needed |
| A network connection | the cloud model has no offline mode |

You do not need an App Store Connect key, a distribution certificate, or anything from the mini. The
first signed build creates an Apple Development certificate if the Mac has none, and registers the
Mac and the new App ID with the team.

## Run it

Look at the checkout before switching branches, in case it holds work in progress:

    git status

Then, from `ios/`:

    Scripts/cloud-reader.sh check                          # builds, then reads one two-row page
    Scripts/cloud-reader.sh fetch ~/graphghan-breadth      # once; about a minute, 19 public pages
    Scripts/cloud-reader.sh measure ~/graphghan-breadth

`check` is the one that says whether the access works. The first run on the MacBook, on 2026-12-26,
stopped at signing, because the capability was not on for the test app's App ID:

    Entitlement com.apple.developer.private-cloud-compute not found and could not be included in profile.

Xcode adds "This likely is not a valid entitlement", but the name is the one Apple documents.
Apple assigns a managed capability to the account, and it still has to be turned on for each App ID.
It is on for this one since 2026-12-27, and `check` passes. If the error comes back: in the developer portal,
under Identifiers, open `com.tylervick.graphghan.cloudreader`, or register it as an explicit App ID
if it is not there. Under Capabilities, turn on "Access to models on Private Cloud Compute" (the name
in Apple's approval mail), save, and run `check` again.

`measure` sends one page per request. Apple limits requests per person per day and does not publish the
number. When the limit is reached the script stops, keeps every pattern it has finished, and the
same command carries on from there the next day. `measure <work> row` sends one row per request, or
several for a long row: about 2,750 for the whole set. On 2026-12-27 Apple refused the run after some
320, and the finished patterns had scored lower than in page mode, so there is little reason to use it.

To read a pattern again, delete its `.json` from `<work>/cloud-page/`.

## What to compare it with

| set | on-device model | cloud model, 2026-12-27 | on-device figure from |
|---|---|---|---|
| the 19 fetched patterns | 703 of 789 rows | 693 | import spec §9.2, less the three patterns below |
| Craigh na Dun | 177 of 184 rows | 121 | import spec §9 |

Import stays with the on-device model; the import spec's §9 has the comparison.

The spec's total, 815 of 903, also counts three patterns that are not in git: the Spotted Horse
blanket (its truth file is in `fixtures/import/real/` on the mini) and two Ravelry PDFs. They show
as "not run" in the table and are left out of its total. A web page that has changed since September
can change the row counts too, so check that the total is still 789 before comparing.

A page-per-request score is not the same test as the on-device one, which read a row at a time after
code had rewritten the spellings the small model trips on. Page mode sends the rows as printed, so it
measures the cloud model on the original text.
