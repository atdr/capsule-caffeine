"""Experimental: merging several markets into one document.

A product id is `<base>.<suffix>`, and the suffix differs between markets while the base
names the same product in each, so pods are matched by id base first. Names differ too
("Ispirazione Arpeggio" in tw is "Arpeggio" in sg), so they only decide when the bases do
not match, as for a few products the markets number differently. Range slugs differ as
well, so ranges are renamed through `ranges.json`, which maps each market's range slug to
a shared name (null for promotions and assortments).
"""

import logging
import re
from dataclasses import dataclass, field

from .document import document
from .promotions import LIMITED, load_range_map
from .scrape import Pod, Range

NON_WORD = re.compile(r"[^\w+]+")

log = logging.getLogger(__name__)


def id_base(pod_id: str) -> str:
    """`7928.80` (tw) and `7928.60` (sg) -> `7928`."""
    return pod_id.split(".", 1)[0]


def pod_key(name: str) -> str:
    """`Starbucks® Blonde Espresso Roast` -> `starbucks blonde espresso roast`."""
    return " ".join(NON_WORD.sub(" ", name.casefold()).split())


@dataclass
class MergedPod:
    name: str
    caffeine_mg: int | None
    image_url: str
    page_url: str
    caffeine_range_mg: tuple[float, float] | None = None
    unlisted_since: str | None = None
    # Follows the pod the figure is taken from: set when that figure is from an earlier build.
    stale_since: str | None = None
    # Follows the pod the figure is taken from, so the figure and its volume stay together.
    serving_ml: int | None = None
    # From the earliest market that rates the pod.
    intensity: int | None = None
    ranges: list[str] = field(default_factory=list)
    available_in: list[str] = field(default_factory=list)


class LinePods:
    """One line's merged pods, found by a market's own id, then by id base, then by name.

    A base that names two or more products in any market is ambiguous, and so is matched by
    name only: whichever product came first would otherwise take the others' partners.
    """

    def __init__(self, ambiguous_bases: set[str] | None = None) -> None:
        self.ambiguous_bases = ambiguous_bases or set()
        self.entries: list[MergedPod] = []
        self.by_market_id: dict[tuple[str, str], MergedPod] = {}
        self.by_base: dict[str, MergedPod] = {}
        self.by_key: dict[str, MergedPod] = {}

    def find(self, locale: str, pod: Pod) -> MergedPod | None:
        # A pod listed in several ranges of one market is the same pod each time.
        if entry := self.by_market_id.get((locale, pod.id)):
            return entry
        base = id_base(pod.id)
        if base not in self.ambiguous_bases:
            entry = self.by_base.get(base)
            # Never two products of one market, even if a name brought this market in.
            if entry and locale not in entry.available_in:
                return entry
        # The same name is the same pod, even within a market: names are the output keys.
        return self.by_key.get(pod_key(pod.name))

    def add(self, locale: str, pod: Pod) -> MergedPod:
        entry = self.find(locale, pod)
        if entry is None:
            entry = MergedPod(
                pod.name,
                pod.caffeine_mg,
                pod.image_url,
                pod.page_url,
                pod.caffeine_range_mg,
                pod.unlisted_since,
                pod.stale_since,
                pod.serving_ml,
                pod.intensity,
            )
            self.entries.append(entry)
        self.by_market_id[locale, pod.id] = entry
        self.by_base.setdefault(id_base(pod.id), entry)
        # Every market's name leads here, so a third market can match on either.
        self.by_key.setdefault(pod_key(pod.name), entry)
        return entry


def canonical_range(line: str, range_: Range, locale: str, range_map: dict) -> str | None:
    line_map = range_map.get(line, {})
    if range_.slug is None:
        # A range the market no longer lists, kept for its carried pods: only its name is
        # known. A shared name is kept; any other gives no range, so the pod falls back to
        # its other ranges, or to Limited Edition, where a vanished seasonal range belongs.
        return range_.name if range_.name in line_map.values() else None
    if range_.slug in line_map:
        return line_map[range_.slug]
    log.warning(
        "Unmapped %s range %s (%r) in %s",
        line,
        range_.slug,
        range_.name,
        locale,
        extra={"kind": "unmapped-range"},
    )
    return range_.name


def figure(caffeine_mg: int | None, caffeine_range_mg: tuple[float, float] | None) -> str:
    """`115 mg`, or `120–300 mg` for a band."""
    return "–".join(map(str, caffeine_range_mg or [caffeine_mg])) + " mg"


def disagrees(entry: MergedPod, pod: Pod) -> bool:
    """A later market's figure contradicts the one already chosen."""
    if pod.caffeine_mg is None or entry.caffeine_mg is None:
        return False
    if pod.caffeine_range_mg:
        low, high = pod.caffeine_range_mg
        return not low <= entry.caffeine_mg <= high
    if entry.caffeine_range_mg:
        low, high = entry.caffeine_range_mg
        return not low <= pod.caffeine_mg <= high
    return pod.caffeine_mg != entry.caffeine_mg


def replaces(entry: MergedPod, pod: Pod) -> bool:
    """A later market's figure is better: any figure over none, a specific one over a band.

    A band's midpoint is not a measurement of the pod (sg gives one band to a whole
    category), so a specific figure wins whichever market comes first. Between two
    specific figures, or two bands, the earlier market still wins.
    """
    if pod.caffeine_mg is None:
        return False
    return entry.caffeine_mg is None or (
        entry.caffeine_range_mg is not None and pod.caffeine_range_mg is None
    )


def unlisted_since(entry: MergedPod, pod: Pod) -> str | None:
    """Unlisted only while no market lists the pod; then since the earliest market's date."""
    if entry.unlisted_since is None or pod.unlisted_since is None:
        return None
    return min(entry.unlisted_since, pod.unlisted_since)


def ambiguous_bases(markets: dict[str, dict[str, list[Range]]]) -> dict[str, set[str]]:
    """{line: id bases that some market uses for two or more distinct pod ids in that line}."""
    ids: dict[tuple[str, str, str], set[str]] = {}
    for locale, market in markets.items():
        for line, ranges in market.items():
            for range_ in ranges:
                for pod in range_.pods:
                    ids.setdefault((line, locale, id_base(pod.id)), set()).add(pod.id)
    found: dict[str, set[str]] = {}
    for (line, _, base), pod_ids in ids.items():
        if len(pod_ids) > 1:
            found.setdefault(line, set()).add(base)
    return found


def merge_markets(
    markets: dict[str, dict[str, list[Range]]], generated_at: str, range_map: dict | None = None
) -> dict:
    """Merge {locale: {line: [Range]}}; earlier locales win names and links.

    Caffeine comes from the earliest market with a specific figure, else the earliest band,
    and the serving volume from the same pod as the figure. Intensity comes from the earliest
    market that rates the pod.
    """
    range_map = load_range_map() if range_map is None else range_map
    ambiguous = ambiguous_bases(markets)
    merged: dict[str, LinePods] = {}
    for locale, market in markets.items():
        for line, ranges in market.items():
            line_pods = merged.setdefault(line, LinePods(ambiguous.get(line)))
            for range_ in ranges:
                shared_range = canonical_range(line, range_, locale, range_map)
                for pod in range_.pods:
                    entry = line_pods.add(locale, pod)
                    entry.unlisted_since = unlisted_since(entry, pod)
                    if entry.intensity is None:
                        entry.intensity = pod.intensity
                    if locale not in entry.available_in:
                        entry.available_in.append(locale)
                    if shared_range and shared_range not in entry.ranges:
                        entry.ranges.append(shared_range)
                    if disagrees(entry, pod):
                        log.warning(
                            "%s %s: %s in %s, %s earlier",
                            line,
                            entry.name,
                            figure(pod.caffeine_mg, pod.caffeine_range_mg),
                            locale,
                            figure(entry.caffeine_mg, entry.caffeine_range_mg),
                            extra={"kind": "disagreement"},
                        )
                    if replaces(entry, pod):
                        # A specific figure drops the band: a range means a midpoint.
                        entry.caffeine_mg = pod.caffeine_mg
                        entry.caffeine_range_mg = pod.caffeine_range_mg
                        entry.stale_since = pod.stale_since
                        entry.serving_ml = pod.serving_ml

    lines: dict[str, dict] = {}
    for line, line_pods in merged.items():
        line_ranges: dict[str, dict] = {}
        for entry in line_pods.entries:
            # Pods listed only under promotions still need a home.
            for range_name in entry.ranges or [LIMITED]:
                pod_entry = {
                    "caffeine_mg": entry.caffeine_mg,
                    "image_url": entry.image_url,
                    "page_url": entry.page_url,
                    "available_in": entry.available_in,
                }
                if entry.caffeine_range_mg:
                    pod_entry["caffeine_range_mg"] = list(entry.caffeine_range_mg)
                if entry.serving_ml:
                    pod_entry["serving_ml"] = entry.serving_ml
                if entry.intensity:
                    pod_entry["intensity"] = entry.intensity
                if entry.unlisted_since:
                    pod_entry["unlisted_since"] = entry.unlisted_since
                if entry.stale_since:
                    pod_entry["stale_since"] = entry.stale_since
                line_ranges.setdefault(range_name, {})[entry.name] = pod_entry
        lines[line] = line_ranges
    return document(lines, list(markets), generated_at, merged=True)
