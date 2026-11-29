"""Carrying pods forward from the previous build.

The published files hold the state: each build reads the previous one (usually the live site),
and a pod the scrape could not give this week is taken from there, unchanged, with a dated
marker saying why. The marker survives later builds, so its date is the first build that
carried the pod, and once it is older than that marker's retention period the pod is dropped.
A pod scraped again comes from the scrape, so the marker goes away by itself.

There are two markers. `unlisted_since` is for a pod that has left its market's listing
(#57): people still have it at home, and seasonal pods often come back. `stale_since` is for
a pod the listing still names but whose product page failed twice (#48); `scrape_market`
carries it in place, and it is dropped sooner, as a page that keeps failing may belong to a
discontinued capsule.
"""

import dataclasses
import logging
from dataclasses import dataclass, field
from datetime import date, timedelta

from .document import entry_pod
from .scrape import Pod, Range

UNLISTED_SINCE = "unlisted_since"
STALE_SINCE = "stale_since"
# How long a carried pod is kept after its marker's date. Unlisted pods: 3 months (D6 in #56),
# long enough for a seasonal capsule to come back. Stale pods: 4 weeks, four weekly runs
# (D2 in #56).
RETENTION = {UNLISTED_SINCE: timedelta(days=91), STALE_SINCE: timedelta(days=28)}

log = logging.getLogger(__name__)


@dataclass
class PreviousPod:
    pod: Pod
    # The market's range names the pod sat in, in file order.
    ranges: list[str] = field(default_factory=list)


class PreviousBuild:
    """One market's previous `capsules.json`, as Pods by line, found by id, page or name."""

    def __init__(self, document: dict | None = None) -> None:
        self.lines: dict[str, list[PreviousPod]] = {}
        self._index: dict[tuple[str, str, str], PreviousPod] = {}
        # Pods the scrape has already dealt with although the listing did not name them, such
        # as one dropped at the end of its stale period: never carried again as unlisted.
        self._settled: set[int] = set()
        for line, ranges in (document or {}).get("lines", {}).items():
            by_name: dict[str, PreviousPod] = {}
            for range_name, pods in ranges.items():
                for name, entry in pods.items():
                    if name not in by_name:
                        by_name[name] = PreviousPod(entry_pod(name, entry))
                    by_name[name].ranges.append(range_name)
            self.lines[line] = list(by_name.values())
            for found in self.lines[line]:
                for key in ("id", "page_url", "name"):
                    self._index.setdefault((line, key, getattr(found.pod, key)), found)

    def settle(self, found: PreviousPod) -> None:
        """Mark `found` as dealt with, so it is not carried as unlisted."""
        self._settled.add(id(found))

    def settled(self, found: PreviousPod) -> bool:
        return id(found) in self._settled

    def find(
        self,
        line: str,
        *,
        pod_id: str | None = None,
        page_url: str | None = None,
        name: str | None = None,
    ) -> PreviousPod | None:
        """The previous pod with this market id, else this product page, else this name."""
        for key, value in (("id", pod_id), ("page_url", page_url), ("name", name)):
            if value is not None and (found := self._index.get((line, key, value))):
                return found
        return None


def carried(pod: Pod, marker: str, today: date) -> Pod | None:
    """`pod` marked as carried since its marker's date, or since today if it is newly carried.

    None once the marker is older than its retention period, when the pod is to be dropped.
    """
    since = getattr(pod, marker) or today.isoformat()
    if today - date.fromisoformat(since) >= RETENTION[marker]:
        return None
    return dataclasses.replace(pod, **{marker: since})


def carry_unlisted(
    locale: str, market: dict[str, list[Range]], previous: PreviousBuild, today: date
) -> dict[str, list[Range]]:
    """`market` plus the previous build's pods that its listing no longer names.

    Each goes back into the ranges it was in, by name: a range the market still lists gets it
    added, and one it no longer lists is kept (with no slug) for as long as it holds a pod.
    Lines not scraped this time are not touched.
    """
    for line, ranges in market.items():
        listed = set()
        for range_ in ranges:
            for pod in range_.pods:
                if found := previous.find(line, pod_id=pod.id, name=pod.name):
                    listed.add(id(found))
        by_name = {}
        for range_ in ranges:
            by_name.setdefault(range_.name, range_)
        for gone in previous.lines.get(line, []):
            if id(gone) in listed or previous.settled(gone):
                continue
            pod = carried(gone.pod, UNLISTED_SINCE, today)
            if pod is None:
                log.info(
                    "%s %s: dropped %s, not listed since %s",
                    locale,
                    line,
                    gone.pod.name,
                    gone.pod.unlisted_since,
                )
                continue
            if gone.pod.unlisted_since is None:
                log.warning(
                    "%s %s: %s is no longer listed, kept as unlisted",
                    locale,
                    line,
                    pod.name,
                    extra={"kind": "unlisted"},
                )
            else:
                log.info("%s %s: %s still not listed", locale, line, pod.name)
            for range_name in gone.ranges:
                if range_name not in by_name:
                    by_name[range_name] = Range(None, range_name)
                    ranges.append(by_name[range_name])
                by_name[range_name].pods.append(pod)
    return market
