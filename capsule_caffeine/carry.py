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
# The alarm (#50): a market's line trips it when more than this share of the previous build's
# listed pods is newly unlisted, which looks like a partial listing response and not a real
# delisting. A line with fewer listed pods than the minimum is too small for a share to mean
# anything (one pod is already 100%), so the alarm skips it.
MAX_UNLISTED_SHARE = 0.25
MIN_PODS_FOR_SHARE = 4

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


def gone_pods(
    ranges: list[Range], before: list[PreviousPod], previous: PreviousBuild, line: str
) -> list[PreviousPod]:
    """The pods in `before` that the scraped `ranges` of `line` do not name.

    Pods the scrape has settled (dropped at the end of their stale period) are on the listing,
    so they are not gone either.
    """
    listed = set()
    for range_ in ranges:
        for pod in range_.pods:
            if found := previous.find(line, pod_id=pod.id, name=pod.name):
                listed.add(id(found))
    return [found for found in before if id(found) not in listed and not previous.settled(found)]


def large_unlisted(
    locale: str, market: dict[str, list[Range]], previous: PreviousBuild
) -> list[str]:
    """A message for each line that lost a large share of its listed pods this build.

    Counts the pods that would newly gain `unlisted_since`, against the previous build's pods
    that were listed (those not already unlisted). Call it before `carry_unlisted`.
    """
    found = []
    for line, ranges in market.items():
        before = [p for p in previous.lines.get(line, []) if p.pod.unlisted_since is None]
        newly = gone_pods(ranges, before, previous, line)
        if len(before) >= MIN_PODS_FOR_SHARE and len(newly) / len(before) > MAX_UNLISTED_SHARE:
            names = ", ".join(sorted(p.pod.name for p in newly))
            found.append(
                f"{locale} {line}: {len(newly)} of {len(before)} listed pods are newly unlisted "
                f"({len(newly) / len(before):.0%}, limit {MAX_UNLISTED_SHARE:.0%}): {names}"
            )
    return found


def large_lost_values(
    locale: str, market: dict[str, list[Range]], previous: PreviousBuild
) -> list[str]:
    """A message for each line where a large share of last week's figures became null.

    Counts the pods this build scraped with no caffeine value whose previous entry had one,
    against the previous build's listed pods that had a value. A layout change on the product
    pages reads this way. Call it before `carry_unlisted`.
    """
    found = []
    for line, ranges in market.items():
        before = [
            p
            for p in previous.lines.get(line, [])
            if p.pod.unlisted_since is None and p.pod.caffeine_mg is not None
        ]
        had_value = {id(p) for p in before}
        lost = sorted(
            {
                pod.name
                for range_ in ranges
                for pod in range_.pods
                if pod.caffeine_mg is None
                and (match := previous.find(line, pod_id=pod.id, name=pod.name))
                and id(match) in had_value
            }
        )
        if len(before) >= MIN_PODS_FOR_SHARE and len(lost) / len(before) > MAX_UNLISTED_SHARE:
            found.append(
                f"{locale} {line}: {len(lost)} of {len(before)} caffeine values became null "
                f"({len(lost) / len(before):.0%}, limit {MAX_UNLISTED_SHARE:.0%}): "
                + ", ".join(lost)
            )
    return found


def carry_unlisted(
    locale: str, market: dict[str, list[Range]], previous: PreviousBuild, today: date
) -> dict[str, list[Range]]:
    """`market` plus the previous build's pods that its listing no longer names.

    Each goes back into the ranges it was in, by name: a range the market still lists gets it
    added, and one it no longer lists is kept (with no slug) for as long as it holds a pod.
    Lines not scraped this time are not touched.
    """
    for line, ranges in market.items():
        by_name = {}
        for range_ in ranges:
            by_name.setdefault(range_.name, range_)
        for gone in gone_pods(ranges, previous.lines.get(line, []), previous, line):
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
