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
| The repo's tools | `mise trust && mise install && mise run setup` at the root, then `mise install` in `ios/` |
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

`check` is the one that says whether the access works. If the build says the profile lacks the
entitlement, turn on "Access to models on Private Cloud Compute" for the CloudReader App ID in the
developer portal, as the message describes, and run it again.

`measure` sends one page per request. Apple limits requests per person per day and does not publish the
number. When the limit is reached the script stops, keeps every pattern it has finished, and the
same command carries on from there the next day. `measure <work> row` sends one row per request instead,
which is hundreds of requests, so leave it until the page run has a number.

To read a pattern again, delete its `.json` from `<work>/cloud-page/`.

## What to compare it with

| set | on-device model | where from |
|---|---|---|
| the 19 fetched patterns | 703 of 789 rows | import spec §9.2, less the three patterns below |
| Craigh na Dun | 177 of 184 rows | import spec §9 |

The spec's total, 815 of 903, also counts three patterns that are not in git: the Spotted Horse
blanket (its truth file is in `fixtures/import/real/` on the mini) and two Ravelry PDFs. They show
as "not run" in the table and are left out of its total. A web page that has changed since September
can change the row counts too, so check that the total is still 789 before comparing.

A page-per-request score is not the same test as the on-device one, which read a row at a time after
code had rewritten the spellings the small model trips on. Page mode sends the rows as printed, so it
measures the cloud model on the original text.
