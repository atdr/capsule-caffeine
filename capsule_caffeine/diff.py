"""Comparing two builds, for deciding whether to publish and for release notes."""

from dataclasses import dataclass, field

IGNORED_KEYS = ("generated_at", "scraper")


@dataclass
class Changes:
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    # Gained or lost `unlisted_since`: left the market's listing, or came back to it.
    unlisted: list[str] = field(default_factory=list)
    relisted: list[str] = field(default_factory=list)
    # Gained or lost `stale_since`: its page could not be read, or could be again.
    stale: list[str] = field(default_factory=list)
    refreshed: list[str] = field(default_factory=list)
    caffeine: list[str] = field(default_factory=list)
    moved: list[str] = field(default_factory=list)
    # Anything else, such as an image, a link, a serving size or an intensity.
    other: bool = False

    def __bool__(self) -> bool:
        return bool(self.listed() or self.other)

    def listed(self) -> list[str]:
        """Every listed change, so `other` means a change none of them explains."""
        return [
            *self.added,
            *self.removed,
            *self.unlisted,
            *self.relisted,
            *self.stale,
            *self.refreshed,
            *self.caffeine,
            *self.moved,
        ]


# (caffeine_mg, caffeine_range_mg), so a range change with the same midpoint still shows.
Caffeine = tuple[int | None, tuple[float, ...] | None]


def _caffeine(pod: dict) -> Caffeine:
    low_high = pod.get("caffeine_range_mg")
    return pod["caffeine_mg"], tuple(low_high) if low_high else None


@dataclass
class _Pod:
    ranges: set[str]
    caffeine: Caffeine
    unlisted_since: str | None
    stale_since: str | None


def _pods(document: dict) -> dict[tuple[str, str], _Pod]:
    """{(line, pod name): pod}"""
    pods: dict[tuple[str, str], _Pod] = {}
    for line, ranges in document["lines"].items():
        for range_name, range_pods in ranges.items():
            for name, pod in range_pods.items():
                found = pods.setdefault(
                    (line, name),
                    _Pod(set(), _caffeine(pod), pod.get("unlisted_since"), pod.get("stale_since")),
                )
                found.ranges.add(range_name)
    return pods


def _content(document: dict | None) -> dict | None:
    if document is None:
        return None
    return {k: v for k, v in document.items() if k not in IGNORED_KEYS}


def compare(old: dict | None, new: dict) -> Changes:
    """What changed from `old` (None when there was no previous build) to `new`."""
    changes = Changes()
    if _content(old) == _content(new):
        return changes
    old_pods = _pods(old) if old else {}
    new_pods = _pods(new)
    for key in sorted(new_pods.keys() - old_pods.keys()):
        changes.added.append(_label(key, new_pods[key]))
    # A pod kept after leaving the listing is removed only when its retention period ends.
    for key in sorted(old_pods.keys() - new_pods.keys()):
        changes.removed.append(_label(key, old_pods[key]))
    for key in sorted(old_pods.keys() & new_pods.keys()):
        old_pod, new_pod = old_pods[key], new_pods[key]
        if new_pod.unlisted_since and not old_pod.unlisted_since:
            changes.unlisted.append(_label(key, new_pod))
        if old_pod.unlisted_since and not new_pod.unlisted_since:
            changes.relisted.append(_label(key, new_pod))
        if new_pod.stale_since and not old_pod.stale_since:
            changes.stale.append(_label(key, new_pod))
        if old_pod.stale_since and not new_pod.stale_since:
            changes.refreshed.append(_label(key, new_pod))
        if old_pod.caffeine != new_pod.caffeine:
            changes.caffeine.append(
                f"{key[0]} / {key[1]}: {_mg(old_pod.caffeine)} → {_mg(new_pod.caffeine)}"
            )
        if old_pod.ranges != new_pod.ranges:
            changes.moved.append(
                f"{key[0]} / {key[1]}: {', '.join(sorted(old_pod.ranges))} → "
                f"{', '.join(sorted(new_pod.ranges))}"
            )
    changes.other = not changes.listed()
    return changes


def _mg(caffeine: Caffeine) -> str:
    value, low_high = caffeine
    if value is None:
        return "no value"
    if low_high:
        return f"{value} mg ({' to '.join(f'{v:g}' for v in low_high)})"
    return f"{value} mg"


def _label(key: tuple[str, str], pod: _Pod) -> str:
    unlisted = f", not listed since {pod.unlisted_since}" if pod.unlisted_since else ""
    stale = f", page unreadable since {pod.stale_since}" if pod.stale_since else ""
    return f"{key[0]} / {key[1]} ({_mg(pod.caffeine)}{unlisted}{stale})"


def summary(changes_by_name: dict[str, Changes]) -> str:
    """Markdown release notes for the files that changed."""
    sections = []
    for name, changes in changes_by_name.items():
        if not changes:
            continue
        parts = [f"### {name}"]
        for title, items in (
            ("Added", changes.added),
            ("Removed", changes.removed),
            ("No longer listed", changes.unlisted),
            ("Listed again", changes.relisted),
            ("Page unreadable, figure carried forward", changes.stale),
            ("Page read again", changes.refreshed),
            ("Caffeine changed", changes.caffeine),
            ("Moved between ranges", changes.moved),
        ):
            if items:
                parts.append(f"**{title}**\n" + "\n".join(f"- {item}" for item in items))
        if changes.other:
            parts.append("Other details changed, such as images, links, serving size or intensity.")
        sections.append("\n\n".join(parts))
    return "\n\n".join(sections) if sections else "No changes."
