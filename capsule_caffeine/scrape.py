"""Scraping capsule ranges and their caffeine content for one nespresso.com market."""

import dataclasses
import logging
import math
import re
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date
from itertools import pairwise
from typing import TYPE_CHECKING, NamedTuple

import requests

from .http import PageError, fetch_embedded_json, naming_url

if TYPE_CHECKING:
    from .carry import PreviousBuild

DOMAIN = "https://www.nespresso.com"
LISTING_SELECTOR = "div[id^=respProductListPLPCapsule]+script"
PRODUCT_SELECTOR = "div[id^=respProductDetailPDPCapsule]+script"
LINES = {
    "Original": "/{locale}/en/order/capsules/original",
    "Vertuo": "/{locale}/en/order/capsules/vertuo",
    "Pro": "/pro/{locale}/en/order/capsules/pro",
}
# English-language markets that publish caffeine content, in priority order. au, hk, my
# and nz run the same site but give no caffeine values; uk, us, ca and ie run another site.
LOCALES = ("tw", "sg")
NUMBER = r"(\d+(?:\.\d+)?)"
# Every pattern starts at the word caffeine (or tw's "Caffine"), and only inside one
# caffeine statement, so no other mg figure on the page, such as a vitamin or sodium
# amount, can be read as the pod's caffeine. A statement is one sentence of a section
# (tw: "Per serving of caffeine is 133mg/80ml"), or a CAFFEINE title together with the
# first sentence of the section after it (sg). The word must stand alone: not
# "decaffeinated", "caffeinated" or "CaffeineContent".
CAFFEINE_WORD = r"\bcaff?e?ine\b"
CAFFEINE_ANCHOR = rf"{CAFFEINE_WORD}\D{{0,20}}?"
CAFFEINE_TITLE = re.compile(rf"\s*{CAFFEINE_WORD}\s*:?\s*", re.IGNORECASE)
SENTENCE_END = re.compile(r"<br\s*/?>|\n|\.(?:\s|$)", re.IGNORECASE)
# sg gives a range: "120 – 300mg per cup", "7mg - 80mg".
MG_RANGE = rf"{NUMBER}\s?(?:mg)?\s*[-–—]\s*{NUMBER}\s?mg"
CAFFEINE_RANGE = re.compile(CAFFEINE_ANCHOR + MG_RANGE, re.IGNORECASE)
# A few sg pages drop the CAFFEINE title and end with a section that is only the range,
# such as "130 - 200mg per cup", straight after the "Made in Switzerland" description.
# That is the last resort: it is read only when no caffeine pattern matched, only as a
# whole section, and only straight after that manufacturing line, the one layout seen.
RANGE_SECTION = re.compile(rf"\s*{MG_RANGE}(?:\s*per cup)?\s*", re.IGNORECASE)
MADE_IN = re.compile(r"\s*made in\b", re.IGNORECASE)
CAFFEINE_MG = re.compile(rf"{CAFFEINE_ANCHOR}{NUMBER}\s?mg", re.IGNORECASE)
# tw Altissio Decaffeinato says "caffeine is 4g/40ml", a typo for mg. Only a single digit
# gram figure per serving is read as mg: 4 g of caffeine is not a plausible reading, and a
# figure with more digits is left unread rather than guessed at.
CAFFEINE_GRAM_TYPO = re.compile(
    rf"{CAFFEINE_ANCHOR}(\d)\s?g(?=\s*/\s*\d+(?:\.\d+)?\s?ml)", re.IGNORECASE
)
# tw states the volume the figure is for straight after it: "115mg/80ml", "56mg / 110ml".
# It is read only there, so a volume elsewhere on the page is never taken for the serving.
SERVING_ML = re.compile(rf"\s*/\s*{NUMBER}\s?ml\b", re.IGNORECASE)
# Product page images are 2000px; the image server resizes them on request.
FALLBACK_IMAGE_WIDTH = 200
ZERO_WIDTH = re.compile(r"[\u200b-\u200d\ufeff]")
PARENTHESISED = re.compile(r"\([^)]*\)")
# Pro pods are sold in boxes of 50 and some markets put that in the name; caffeine_mg is
# per capsule, so the box size does not belong there.
BOX_SUFFIX = re.compile(r"\s*\b\d+\s*capsules?\s*box\s*$", re.IGNORECASE)
# How many product pages of a line may still fail after their retry, to be carried forward
# from the previous build: 3, or 5% of the line's pages if that is more (#48). Beyond that the
# site or the parser is at fault rather than a single dead page, and the run fails.
MAX_FAILED_PAGES = 3
MAX_FAILED_SHARE = 0.05

log = logging.getLogger(__name__)


@dataclass
class Pod:
    name: str
    id: str
    caffeine_mg: int | None
    image_url: str
    page_url: str
    caffeine_range_mg: tuple[float, float] | None = None
    # The date of the first build that no longer found the pod in its market's listing. Only a pod
    # carried forward from the previous build (see carry.py) has one.
    unlisted_since: str | None = None
    # The date of the first build that could not read the pod's product page, although the
    # listing still names it: its figure is from an earlier build (see carry.py).
    stale_since: str | None = None
    # The volume the caffeine figure is stated for, when the page gives one (tw: "115mg/80ml").
    serving_ml: int | None = None
    # Nespresso's intensity rating; None for a pod the site does not rate (see parse_intensity).
    intensity: int | None = None


class Reading(NamedTuple):
    """What a product page says about its caffeine."""

    caffeine_mg: int | None = None
    # (low, high) when the page gives a range; caffeine_mg is then its midpoint.
    caffeine_range_mg: tuple[float, float] | None = None
    # The volume the figure is for, read only from the same statement as the figure.
    serving_ml: int | None = None


@dataclass
class Range:
    # None for a range carried forward from the previous build that the market no longer lists,
    # since a published file keeps range names only.
    slug: str | None
    name: str
    pods: list[Pod] = field(default_factory=list)


def tidy_name(name: str) -> str:
    """Strip invisible characters, spacing and a trailing box size ("50 Capsule Box"); turn
    SHOUTED NAMES into title case.

    Parenthesised sizes such as "(25ml - 80ml)" are left alone.
    """
    words = BOX_SUFFIX.sub("", " ".join(ZERO_WIDTH.sub("", name).split())).split()
    outside_brackets = PARENTHESISED.sub("", " ".join(words))
    if any(c.isalpha() for c in outside_brackets) and outside_brackets.isupper():
        words = [w.capitalize() if w.isupper() else w for w in words]
    return " ".join(words)


def range_categories(categories: list[dict]) -> list[dict]:
    """Named categories that are capsule ranges (children of `.../cat/capsule-range`).

    Unnamed ones, such as sg's limited edition label, are badges rather than ranges.
    """
    return [
        c
        for c in categories
        if c.get("name")
        and any(s.endswith("/cat/capsule-range") for s in c.get("superCategories") or [])
    ]


def range_slug(category_id: str) -> str:
    """`nesclub2.tw.b2c/cat/capsule-range-espressos` -> `capsule-range-espressos`."""
    return category_id.rsplit("/cat/", 1)[-1]


def pods_in_range(products: list[dict], range_id: str) -> list[dict]:
    """Single capsules in a range, leaving out sleeves and bundles."""
    return [
        p
        for p in products
        if range_id in p.get("ranges", [])
        and p.get("type") == "capsule"
        and p.get("unitQuantity") == 1
    ]


def _round(value: float) -> int:
    return int(value + 0.5)


def _number(text: str) -> float:
    value = float(text)
    return int(value) if value.is_integer() else value


def parse_caffeine(product: dict) -> Reading:
    """Caffeine in mg, the (low, high) range when the page gives one, and the volume the
    figure is stated for, from the ingredients text.

    For a range the single value is its midpoint.
    """
    sections = product.get("ingredients") or []
    statements = list(_caffeine_statements([i.get("text", "") for i in sections]))
    for pattern in (CAFFEINE_RANGE, CAFFEINE_MG, CAFFEINE_GRAM_TYPO):
        for statement in statements:
            if match := pattern.search(statement):
                serving = SERVING_ML.match(statement, match.end())
                serving_ml = _round(float(serving.group(1))) if serving else None
                if pattern is CAFFEINE_RANGE:
                    return Reading(*_range(match), serving_ml)
                return Reading(_round(float(match.group(1))), None, serving_ml)
    for before, section in pairwise(sections):
        if (
            _section_type(before) == "DESCRIPTION"
            and MADE_IN.match(before.get("text", ""))
            and (match := RANGE_SECTION.fullmatch(section.get("text", "")))
        ):
            return Reading(*_range(match))
    return Reading()


def parse_intensity(product: dict) -> int | None:
    """The product's intensity rating, or None when it has none.

    The site gives every product an integer, and 0 for those it does not rate: flavoured and
    milk recipe pods, functional ones such as Ginseng Delight, and Starbucks pods, which use
    their own scale. 0 is therefore no rating rather than the mildest coffee.
    """
    value = product.get("intensity")
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    return None


def _caffeine_statements(texts: list[str]) -> Iterator[str]:
    """Each sentence of each section, a CAFFEINE title joined to the sentence after it."""
    for i, text in enumerate(texts):
        if CAFFEINE_TITLE.fullmatch(text):
            following = texts[i + 1] if i + 1 < len(texts) else ""
            yield f"{text} {SENTENCE_END.split(following)[0]}"
        else:
            yield from SENTENCE_END.split(text)


def _section_type(section: dict) -> str | None:
    """`TITLE` or `DESCRIPTION`, the kind of an ingredients section, if the page says."""
    return (section.get("type") or {}).get("code")


def _range(match: re.Match) -> tuple[int, tuple[float, float]]:
    low, high = sorted((_number(match.group(1)), _number(match.group(2))))
    return _round((low + high) / 2), (low, high)


def image_url(item: dict, product: dict) -> str:
    """The small listing image (320px), else the product image resized."""
    if url := (item.get("image") or {}).get("url"):
        return DOMAIN + url
    return f"{DOMAIN}{product['image']['url']}?imwidth={FALLBACK_IMAGE_WIDTH}"


def scrape_pod(session: requests.Session, item: dict) -> Pod:
    page_url = DOMAIN + item["url"]
    page = fetch_embedded_json(session, page_url, PRODUCT_SELECTOR)
    with naming_url(page_url):
        product = page["configuration"]["eCommerceData"]["product"]
        reading = parse_caffeine(product)
        pod = Pod(
            name=tidy_name(product["name"]),
            id=item["internationalId"],
            caffeine_mg=reading.caffeine_mg,
            image_url=image_url(item, product),
            page_url=page_url,
            caffeine_range_mg=reading.caffeine_range_mg,
            serving_ml=reading.serving_ml,
            intensity=parse_intensity(product),
        )
    if pod.caffeine_mg is None:
        log.warning(
            "No caffeine value for %s (%s)", pod.name, page_url, extra={"kind": "no-caffeine"}
        )
    log.info("  %s: %s mg", pod.name, pod.caffeine_mg)
    return pod


@dataclass
class _Queued:
    """A product page that failed, held in its ranges until it is tried again."""

    line: str
    item: dict
    error: PageError

    @property
    def url(self) -> str:
        return DOMAIN + self.item["url"]


def scrape_line(
    session: requests.Session,
    locale: str,
    line: str,
    delay_s: float = 0.0,
    queue: list[_Queued] | None = None,
) -> list[Range]:
    """The line's ranges and pods. With a `queue`, a product page that fails is added to it,
    and its place in the ranges is held by that entry, instead of failing the line."""
    listing_url = DOMAIN + LINES[line].format(locale=locale)
    page = fetch_embedded_json(session, listing_url, LISTING_SELECTOR)
    with naming_url(listing_url):
        return _scrape_ranges(session, locale, line, page, delay_s, queue)


def _scrape_ranges(
    session: requests.Session,
    locale: str,
    line: str,
    page: dict,
    delay_s: float,
    queue: list[_Queued] | None,
) -> list[Range]:
    data = page["configuration"]["eCommerceData"]
    # A pod listed in several ranges is fetched once.
    pods_by_url: dict[str, Pod | _Queued] = {}
    ranges = []
    for category in range_categories(data["categories"]):
        range_ = Range(range_slug(category["id"]), tidy_name(category["name"]))
        log.info("%s %s: %s", locale, line, range_.name)
        for item in pods_in_range(data["products"], category["id"]):
            if item["url"] not in pods_by_url:
                try:
                    pods_by_url[item["url"]] = scrape_pod(session, item)
                except PageError as error:
                    if queue is None:
                        raise
                    log.info("%s %s: will try again: %s", locale, line, error)
                    pods_by_url[item["url"]] = _Queued(line, item, error)
                    queue.append(pods_by_url[item["url"]])
                time.sleep(delay_s)
            range_.pods.append(pods_by_url[item["url"]])
        if range_.pods:
            ranges.append(range_)
    return ranges


def scrape_market(
    session: requests.Session,
    locale: str,
    lines=tuple(LINES),
    delay_s: float = 0.0,
    previous: "PreviousBuild | None" = None,
    today: date | None = None,
) -> dict[str, list[Range]]:
    """Return {line: [Range]} for one market.

    A product page that fails is tried once more after every line has been scraped. If it
    fails again, its pod is carried from `previous` (the previous build), marked
    `stale_since`, or left out when `previous` does not have it. Without `previous`, or with
    more failed pages in a line than its budget allows, the run fails with a PageError.
    A listing page that fails always fails the run, since without it the line is empty.
    """
    queue: list[_Queued] = []
    market = {line: scrape_line(session, locale, line, delay_s, queue) for line in lines}
    if not queue:
        return market
    failed: dict[str, list[_Queued]] = {}
    found: dict[int, Pod | None] = {}
    for queued in queue:
        time.sleep(delay_s)
        try:
            found[id(queued)] = scrape_pod(session, queued.item)
            log.info("%s %s: read %s on the second try", locale, queued.line, queued.url)
        except PageError as error:
            queued.error = error
            failed.setdefault(queued.line, []).append(queued)
    for line, line_failed in failed.items():
        if previous is None:
            # Nothing to carry the pod from, and leaving it out would look like a removal.
            raise line_failed[0].error
        pages = {
            pod.page_url if isinstance(pod, Pod) else pod.url
            for range_ in market[line]
            for pod in range_.pods
        }
        # Rounded down: a budget may not exceed both the page count and the share.
        budget = max(MAX_FAILED_PAGES, math.floor(MAX_FAILED_SHARE * len(pages)))
        if len(line_failed) > budget:
            raise PageError(
                f"{locale} {line}: {len(line_failed)} of {len(pages)} product pages failed "
                f"twice, more than the {budget} that can be carried forward: "
                + "; ".join(str(queued.error) for queued in line_failed)
            )
        for queued in line_failed:
            found[id(queued)] = _stale_pod(locale, queued, previous, today or date.today())
    for line, ranges in market.items():
        for range_ in ranges:
            range_.pods = [
                found[id(pod)] if isinstance(pod, _Queued) else pod for pod in range_.pods
            ]
            range_.pods = [pod for pod in range_.pods if pod is not None]
        market[line] = [range_ for range_ in ranges if range_.pods]
    return market


def _stale_pod(locale: str, queued: _Queued, previous: "PreviousBuild", today: date) -> Pod | None:
    """The previous build's entry for a pod whose page failed twice, marked `stale_since`.

    None, so the pod is left out, once it has been stale for its retention period, or when the
    previous build does not have it: a pod that was never published cannot look removed.
    """
    # carry.py builds on this module, so it is imported here rather than at the top.
    from .carry import STALE_SINCE, carried

    where = f"{locale} {queued.line}"
    pod_id = queued.item.get("internationalId")
    match = previous.find(queued.line, pod_id=pod_id, page_url=queued.url)
    if match is None:
        log.warning(
            "%s: left out, its page failed twice and the previous build does not have it: %s",
            where,
            queued.error,
            extra={"kind": "stale"},
        )
        return None
    # Still listed, so not unlisted, whatever the previous build said. Settled either way, so
    # carry_unlisted does not bring it back as unlisted once it is dropped here.
    previous.settle(match)
    listed = dataclasses.replace(match.pod, unlisted_since=None, page_url=queued.url)
    pod = carried(listed, STALE_SINCE, today)
    if pod is None:
        log.warning(
            "%s: dropped %s, its page unreadable since %s: %s",
            where,
            match.pod.name,
            match.pod.stale_since,
            queued.error,
            extra={"kind": "stale"},
        )
    elif match.pod.stale_since is None:
        log.warning(
            "%s: %s carried from the previous build, its page failed twice: %s",
            where,
            pod.name,
            queued.error,
            extra={"kind": "stale"},
        )
    else:
        log.warning(
            "%s: %s still carried, its page unreadable since %s: %s",
            where,
            pod.name,
            pod.stale_since,
            queued.error,
            extra={"kind": "stale"},
        )
    return pod
