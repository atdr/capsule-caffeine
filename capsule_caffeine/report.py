"""Collecting the warnings a scrape logs, to write them as Markdown or annotations."""

import logging
from dataclasses import dataclass
from pathlib import Path

# Kinds that call for an action stay open in the report. The others describe the data as it
# is and are collapsed, so a steady state does not drown out something new.
UNMAPPED_RANGE = "unmapped-range"
NO_CAFFEINE = "no-caffeine"
DISAGREEMENT = "disagreement"
KNOWN_EXCEPTION = "known-exception"
MERGED_PROBLEM = "merged-problem"
ERROR = "error"
UNLISTED = "unlisted"
LARGE_CHANGE = "large-change"
STALE = "stale"
OTHER = "other"

# kind: (heading, what to do about it, shown open)
KINDS = {
    ERROR: ("Errors", "These stop the data from being published.", True),
    UNMAPPED_RANGE: ("Unmapped ranges", "Add each slug to `ranges.json`.", True),
    LARGE_CHANGE: (
        "Large changes since the previous build",
        "Accepted with `--accept-large-change`. Check that the listing and product pages "
        "read completely.",
        True,
    ),
    STALE: (
        "Product pages that failed twice",
        "Each pod is carried from the previous build, marked `stale_since`, and dropped after "
        "4 weeks. Check the page: it may be gone, or read differently now.",
        True,
    ),
    KNOWN_EXCEPTION: (
        "Known exceptions that no longer apply",
        "Remove them from `KNOWN_WITHOUT_FIGURES`.",
        True,
    ),
    MERGED_PROBLEM: (
        "Problems in the merged file",
        "It is experimental, so none blocks a publish.",
        True,
    ),
    OTHER: ("Other warnings", "", True),
    NO_CAFFEINE: ("Pods with no caffeine value", "", False),
    DISAGREEMENT: ("Markets that disagree on a figure", "", False),
    UNLISTED: (
        "Pods newly gone from the listing",
        "They are kept, marked `unlisted_since`, and dropped after 3 months.",
        False,
    ),
}


@dataclass(frozen=True)
class Entry:
    kind: str
    message: str


class Collector(logging.Handler):
    """Keeps every warning logged under `capsule_caffeine`, by the `kind` it was logged with.

    Errors are kept too, under their own kind, so a failed run says why in the same report.
    """

    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.warnings: list[Entry] = []

    def emit(self, record: logging.LogRecord) -> None:
        kind = ERROR if record.levelno >= logging.ERROR else getattr(record, "kind", OTHER)
        self.warnings.append(Entry(kind if kind in KINDS else OTHER, record.getMessage()))


def markdown(warnings: list[Entry]) -> str:
    """A report for $GITHUB_STEP_SUMMARY: actionable kinds open, steady state collapsed."""
    if not warnings:
        return "## Scrape warnings\n\nNone.\n"
    counts = {kind: sum(w.kind == kind for w in warnings) for kind in KINDS}
    lines = ["## Scrape warnings", "", f"{len(warnings)} in all.", ""]
    for kind, (heading, advice, is_open) in KINDS.items():
        found = [w.message for w in warnings if w.kind == kind]
        if not found:
            continue
        bullets = [f"- {message}" for message in found]
        if is_open:
            lines += [f"### {heading} ({counts[kind]})", ""]
            lines += [advice, ""] if advice else []
            lines += bullets + [""]
        else:
            lines += [
                "<details>",
                f"<summary>{heading} ({counts[kind]})</summary>",
                "",
                *bullets,
                "",
                "</details>",
                "",
            ]
    return "\n".join(lines)


def annotations(warnings: list[Entry]) -> list[str]:
    """GitHub Actions `::error::` and `::warning::` commands for what needs action."""
    return [
        f"::{'error' if w.kind == ERROR else 'warning'} title={KINDS[w.kind][0]}::"
        f"{_escape(w.message)}"
        for w in warnings
        if w.kind in (ERROR, UNMAPPED_RANGE, STALE, KNOWN_EXCEPTION, LARGE_CHANGE)
    ]


def _escape(message: str) -> str:
    # The escapes GitHub Actions expects in the data of a workflow command.
    return message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def write_markdown(path: Path, warnings: list[Entry]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(markdown(warnings), encoding="utf-8")
