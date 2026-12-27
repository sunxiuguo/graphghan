"""What a check says about a document: one shape for a refusal, a warning and a plain fact (#263).

`code` is the contract the Python and Swift readers share (docs/chart-format.md §Verification);
`message` is for people and may differ between readers.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# `ask`: proved wrong, but the document cannot say which side is the mistake. A writer does not
# write one, an importer puts it to the maker, and a reader opens the document and shows it.
SEVERITIES = ("refuse", "ask", "warn", "info")
CERTAINTIES = ("proved", "likely")


@dataclass(frozen=True)
class Finding:
    code: str
    message: str
    severity: str = "refuse"
    certainty: str = "proved"
    where: dict = field(default_factory=dict)

    def __post_init__(self):
        if self.severity not in SEVERITIES or self.certainty not in CERTAINTIES:
            raise ValueError(f"unknown severity or certainty: {self.severity!r}, {self.certainty!r}")
        # The rule the project rests on (#50): only what is proved may stop a maker.
        if self.severity == "refuse" and self.certainty != "proved":
            raise ValueError(f"{self.code}: only a proved finding may refuse")
