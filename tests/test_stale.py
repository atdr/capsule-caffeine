"""A product page that fails is tried again, then carried forward marked `stale_since` (#48)."""

import json
import logging
from datetime import date

import pytest

from capsule_caffeine import cli, scrape
from capsule_caffeine.carry import (
    RETENTION,
    STALE_SINCE,
    PreviousBuild,
    carry_unlisted,
    large_unlisted,
)
from capsule_caffeine.diff import compare, summary
from capsule_caffeine.document import entry_pod, market_document, pod_entry
from capsule_caffeine.http import PageError
from capsule_caffeine.merge import merge_markets
from capsule_caffeine.report import Collector, annotations, markdown
from capsule_caffeine.scrape import DOMAIN, Pod, Range, scrape_market
from capsule_caffeine.site import market_page
from capsule_caffeine.validate import schema_problems

from .conftest import FakeResponse, FakeSession, category, listing_page, product, product_page
from .test_carry import NOW, TODAY, entry, previous_doc, write

LISTING = f"{DOMAIN}/tw/en/order/capsules/original"
VERTUO = f"{DOMAIN}/tw/en/order/capsules/vertuo"
RISTRETTO = f"{DOMAIN}/p/ristretto"
ARPEGGIO = f"{DOMAIN}/p/arpeggio"
# A page served without its component, as a changed layout or an error page would be.
BROKEN = "<html><body>Something went wrong</body></html>"


class FlakySession(FakeSession):
    """Serves a broken page for each url's first `failures[url]` requests."""

    def __init__(self, pages, failures):
        super().__init__(pages)
        self.failures = dict(failures)

    def get(self, url, timeout=None):
        if self.failures.get(url, 0) > 0:
            self.failures[url] -= 1
            self.requests.append(url)
            return FakeResponse(BROKEN)
        return super().get(url, timeout)


def tw_pages(*, vertuo=False):
    """tw Original with Ristretto and Arpeggio in Espresso, Ristretto also in Barista."""
    categories = [
        category("tw", "capsule-range-espressos", "Espresso"),
        category("tw", "capsule-range-barista", "Barista Creations"),
    ]
    products = [
        product("tw", "/p/ristretto", ["capsule-range-espressos", "capsule-range-barista"]),
        product("tw", "/p/arpeggio", ["capsule-range-espressos"], pid="1001.80"),
    ]
    pages = {
        LISTING: listing_page(categories, products),
        RISTRETTO: product_page("Ristretto", ["Per serving of caffeine is 120mg/25ml"]),
        ARPEGGIO: product_page("Arpeggio", ["Caffeine about 60 mg per cup"]),
    }
    if vertuo:
        pages[VERTUO] = listing_page([], [])
    return pages


# Last week's build had Ristretto at 125 mg, once kept as unlisted.
LAST_WEEK = previous_doc(
    {
        "Original": {
            "Espresso": {
                "Ristretto": {
                    **entry("1000.80", 125),
                    "page_url": RISTRETTO,
                    "unlisted_since": "2026-11-09",
                },
                "Arpeggio": {**entry("1001.80", 60), "page_url": ARPEGGIO},
            }
        }
    }
)


def test_entry_pod_round_trips_stale_since():
    marked = entry("7001.80", stale_since="2026-11-16")
    assert pod_entry(entry_pod("Pod", marked)) == marked
    assert schema_problems(previous_doc({"Original": {"Espresso": {"Pod": marked}}})) == []
    bad = entry("7001.80", stale_since="last week")
    assert schema_problems(previous_doc({"Original": {"Espresso": {"Pod": bad}}}))


def test_a_failed_page_is_tried_again_after_every_line(monkeypatch):
    slept = []
    monkeypatch.setattr(scrape.time, "sleep", slept.append)
    session = FlakySession(tw_pages(vertuo=True), {RISTRETTO: 1})

    market = scrape_market(session, "tw", ["Original", "Vertuo"], delay_s=0.5)

    ristretto = market["Original"][0].pods[0]
    assert (ristretto.name, ristretto.caffeine_mg, ristretto.stale_since) == (
        "Ristretto",
        120,
        None,
    )
    # The same Pod in both its ranges, in the listing's order.
    assert market["Original"][1].pods == [ristretto]
    assert [p.name for p in market["Original"][0].pods] == ["Ristretto", "Arpeggio"]
    # Tried again only once the other line's listing had been read, after the usual delay.
    assert session.requests == [LISTING, RISTRETTO, ARPEGGIO, VERTUO, RISTRETTO]
    assert slept == [0.5, 0.5, 0.5]


def test_a_page_that_fails_twice_is_carried_from_the_previous_build(monkeypatch, caplog):
    session = FlakySession(tw_pages(), {RISTRETTO: 2})
    with caplog.at_level(logging.INFO, "capsule_caffeine"):
        market = scrape_market(
            session, "tw", ["Original"], previous=PreviousBuild(LAST_WEEK), today=TODAY
        )
    doc = market_document("tw", market, NOW)
    lines = doc["lines"]["Original"]

    assert schema_problems(doc) == []
    # Last week's figure, in this week's ranges, and no longer unlisted: the listing names it.
    carried = {**entry("1000.80", 125), "page_url": RISTRETTO, "stale_since": "2026-11-23"}
    assert lines["Espresso"]["Ristretto"] == carried
    assert lines["Barista Creations"]["Ristretto"] == carried
    assert "stale_since" not in lines["Espresso"]["Arpeggio"]
    stale = [r.getMessage() for r in caplog.records if getattr(r, "kind", None) == "stale"]
    assert len(stale) == 1
    assert stale[0].startswith(
        "tw Original: Ristretto carried from the previous build, its page failed twice: "
        + RISTRETTO
    )


def test_a_stale_pod_keeps_its_date_until_four_weeks_have_passed(caplog):
    since = "2026-11-02"
    previous = PreviousBuild(
        previous_doc(
            {
                "Original": {
                    "Espresso": {
                        "Ristretto": {
                            **entry("1000.80"),
                            "page_url": RISTRETTO,
                            "stale_since": since,
                        },
                        "Arpeggio": {**entry("1001.80", 60), "page_url": ARPEGGIO},
                    }
                }
            }
        )
    )
    retention = RETENTION[STALE_SINCE]
    assert retention.days == 28

    def build(today):
        session = FlakySession(tw_pages(), {RISTRETTO: 2})
        market = scrape_market(session, "tw", ["Original"], previous=previous, today=today)
        return market_document("tw", market, NOW)["lines"]["Original"]["Espresso"]

    last_day = date.fromisoformat(since) + retention - date.resolution
    assert build(last_day)["Ristretto"]["stale_since"] == since
    with caplog.at_level(logging.WARNING, "capsule_caffeine"):
        dropped = build(last_day + date.resolution)
    assert set(dropped) == {"Arpeggio"}
    assert caplog.messages[-1].startswith(
        f"tw Original: dropped Ristretto, its page unreadable since {since}: "
    )
    # Read again: the mark goes, with no special handling.
    session = FlakySession(tw_pages(), {})
    market = scrape_market(session, "tw", ["Original"], previous=previous, today=TODAY)
    assert market["Original"][0].pods[0].stale_since is None


def test_a_pod_dropped_at_the_end_of_its_stale_period_is_not_kept_as_unlisted():
    since = "2026-11-02"
    previous = PreviousBuild(
        previous_doc(
            {
                "Original": {
                    "Espresso": {
                        "Ristretto": {
                            **entry("1000.80"),
                            "page_url": RISTRETTO,
                            "stale_since": since,
                        },
                        "Arpeggio": {**entry("1001.80", 60), "page_url": ARPEGGIO},
                    }
                }
            }
        )
    )
    today = date.fromisoformat(since) + RETENTION[STALE_SINCE]
    session = FlakySession(tw_pages(), {RISTRETTO: 2})
    market = scrape_market(session, "tw", ["Original"], previous=previous, today=today)
    market = carry_unlisted("tw", market, previous, today)
    pods = [pod.name for range_ in market["Original"] for pod in range_.pods]
    # Still on the listing, so dropping it is final: it does not come back as unlisted.
    assert "Ristretto" not in pods


def test_pods_dropped_at_the_end_of_their_stale_period_do_not_trip_the_alarm():
    # Four listed pods last week, three of them stale since long enough to be dropped now.
    categories = [category("tw", "capsule-range-espressos", "Espresso")]
    urls = [f"/p/pod-{i}" for i in range(4)]
    products = [
        product("tw", url, ["capsule-range-espressos"], pid=f"{i}.80") for i, url in enumerate(urls)
    ]
    pages = {LISTING: listing_page(categories, products)}
    pages |= {DOMAIN + url: product_page(url, ["Caffeine 60 mg"]) for url in urls}
    since = "2026-10-01"
    previous = PreviousBuild(
        previous_doc(
            {
                "Original": {
                    "Espresso": {
                        u: {
                            **entry(f"{i}.80"),
                            "page_url": DOMAIN + u,
                            **({"stale_since": since} if i < 3 else {}),
                        }
                        for i, u in enumerate(urls)
                    }
                }
            }
        )
    )
    session = FlakySession(pages, {DOMAIN + url: 2 for url in urls[:3]})
    market = scrape_market(session, "tw", ["Original"], previous=previous, today=TODAY)
    assert [pod.name for pod in market["Original"][0].pods] == ["/p/pod-3"]
    # The listing still names all four, so none of them is newly unlisted.
    assert large_unlisted("tw", market, previous) == []


def test_without_a_previous_build_a_page_that_fails_twice_fails_the_run():
    session = FlakySession(tw_pages(), {RISTRETTO: 2})
    with pytest.raises(PageError) as caught:
        scrape_market(session, "tw", ["Original"])
    assert str(caught.value).startswith(RISTRETTO)


def test_a_pod_the_previous_build_does_not_have_is_left_out(caplog):
    session = FlakySession(tw_pages(), {ARPEGGIO: 2})
    previous = PreviousBuild(previous_doc({"Original": {"Espresso": {}}}))
    with caplog.at_level(logging.WARNING, "capsule_caffeine"):
        market = scrape_market(session, "tw", ["Original"], previous=previous, today=TODAY)
    # Never published, so leaving it out cannot read as a removal.
    assert [[p.name for p in r.pods] for r in market["Original"]] == [["Ristretto"], ["Ristretto"]]
    assert caplog.messages[0].startswith(
        "tw Original: left out, its page failed twice and the previous build does not have it: "
        + ARPEGGIO
    )


def test_more_failed_pages_than_the_budget_fail_the_run():
    categories = [category("tw", "capsule-range-espressos", "Espresso")]
    urls = [f"/p/pod-{i}" for i in range(5)]
    products = [
        product("tw", url, ["capsule-range-espressos"], pid=f"{i}.80") for i, url in enumerate(urls)
    ]
    pages = {LISTING: listing_page(categories, products)}
    pages |= {DOMAIN + url: product_page(url, ["Caffeine 60 mg"]) for url in urls}
    previous = PreviousBuild(
        previous_doc(
            {
                "Original": {
                    "Espresso": {
                        u: {**entry(f"{i}.80"), "page_url": DOMAIN + u} for i, u in enumerate(urls)
                    }
                }
            }
        )
    )

    # Three may be carried in a small line.
    three = FlakySession(pages, {DOMAIN + url: 2 for url in urls[:3]})
    market = scrape_market(three, "tw", ["Original"], previous=previous, today=TODAY)
    assert sum(p.stale_since is not None for p in market["Original"][0].pods) == 3

    four = FlakySession(pages, {DOMAIN + url: 2 for url in urls[:4]})
    with pytest.raises(PageError) as caught:
        scrape_market(four, "tw", ["Original"], previous=previous, today=TODAY)
    message = str(caught.value)
    assert message.startswith("tw Original: 4 of 5 product pages failed twice, more than the 3")
    assert all(DOMAIN + url in message for url in urls[:4])


def test_the_share_budget_is_rounded_down():
    # 5% of 61 pages is 3.05, so the budget stays 3 and a fourth failed page fails the run.
    categories = [category("tw", "capsule-range-espressos", "Espresso")]
    urls = [f"/p/pod-{i}" for i in range(61)]
    products = [
        product("tw", url, ["capsule-range-espressos"], pid=f"{i}.80") for i, url in enumerate(urls)
    ]
    pages = {LISTING: listing_page(categories, products)}
    pages |= {DOMAIN + url: product_page(url, ["Caffeine 60 mg"]) for url in urls}
    previous = PreviousBuild(
        previous_doc(
            {
                "Original": {
                    "Espresso": {
                        u: {**entry(f"{i}.80"), "page_url": DOMAIN + u} for i, u in enumerate(urls)
                    }
                }
            }
        )
    )
    four = FlakySession(pages, {DOMAIN + url: 2 for url in urls[:4]})
    with pytest.raises(PageError, match="4 of 61 product pages failed twice, more than the 3"):
        scrape_market(four, "tw", ["Original"], previous=previous, today=TODAY)


def test_a_failed_listing_page_still_fails_the_run():
    session = FlakySession(tw_pages(), {LISTING: 2})
    with pytest.raises(PageError) as caught:
        scrape_market(session, "tw", ["Original"], previous=PreviousBuild(LAST_WEEK), today=TODAY)
    assert str(caught.value).startswith(LISTING)
    assert session.requests == [LISTING]


def stale(found: Pod, since: str) -> Pod:
    found.stale_since = since
    return found


def test_merged_pod_is_stale_when_its_figure_comes_from_a_stale_pod():
    range_map = {"Original": {"espresso": "Espresso"}}

    def pod(name, pod_id, mg, band=None):
        return Pod(name, pod_id, mg, f"https://x/{pod_id}.png", f"https://x/{pod_id}", band)

    tw = {
        "Original": [
            Range(
                "espresso",
                "Espresso",
                [
                    # tw's figure is stale; sg's fresh one agrees but comes second.
                    stale(pod("Ristretto", "1000.80", 120), "2026-11-16"),
                    # tw gives only a band, stale; sg's specific figure replaces it.
                    stale(pod("Arpeggio", "1001.80", 90, (60, 120)), "2026-11-16"),
                ],
            )
        ]
    }
    sg = {
        "Original": [
            Range(
                "espresso",
                "Espresso",
                [pod("Ristretto", "1000.60", 120), pod("Arpeggio", "1001.60", 70)],
            )
        ]
    }
    doc = merge_markets({"tw": tw, "sg": sg}, NOW, range_map)
    espresso = doc["lines"]["Original"]["Espresso"]

    assert schema_problems(doc) == []
    assert espresso["Ristretto"]["stale_since"] == "2026-11-16"
    assert espresso["Arpeggio"]["caffeine_mg"] == 70
    assert "stale_since" not in espresso["Arpeggio"]


def test_diff_reads_a_stale_mark_as_its_own_change():
    old = previous_doc({"Original": {"Espresso": {"Bica": entry("1.80"), "Tokyo": entry("2.80")}}})
    old["lines"]["Original"]["Espresso"]["Tokyo"]["stale_since"] = "2026-11-16"
    new = json.loads(json.dumps(old))
    new["lines"]["Original"]["Espresso"]["Bica"]["stale_since"] = "2026-11-23"
    del new["lines"]["Original"]["Espresso"]["Tokyo"]["stale_since"]

    changes = compare(old, new)
    assert changes.stale == ["Original / Bica (70 mg, page unreadable since 2026-11-23)"]
    assert changes.refreshed == ["Original / Tokyo (70 mg)"]
    assert not (changes.removed or changes.caffeine or changes.other)
    assert summary({"tw": changes}) == (
        "### tw\n\n**Page unreadable, figure carried forward**\n"
        "- Original / Bica (70 mg, page unreadable since 2026-11-23)"
        "\n\n**Page read again**\n- Original / Tokyo (70 mg)"
    )
    expired = json.loads(json.dumps(new))
    del expired["lines"]["Original"]["Espresso"]["Bica"]
    assert compare(new, expired).removed == [
        "Original / Bica (70 mg, page unreadable since 2026-11-23)"
    ]


def test_site_links_a_stale_pod_and_says_since_when():
    doc = previous_doc(
        {"Original": {"Espresso": {"Bica": entry("1.80", stale_since="2026-11-16")}}}
    )
    html = market_page("tw", doc)
    assert (
        '<a href="https://x/1.80">Bica</a> <span class="muted">(page unreadable since 2026-11-16)'
        "</span>"
    ) in html


def test_report_keeps_stale_pods_open_and_annotated():
    collector = Collector()
    log = logging.getLogger("capsule_caffeine.test")
    log.addHandler(collector)
    try:
        log.warning("tw Original: Bica carried", extra={"kind": "stale"})
    finally:
        log.removeHandler(collector)
    assert "### Product pages that failed twice (1)" in markdown(collector.warnings)
    assert annotations(collector.warnings) == [
        "::warning title=Product pages that failed twice::tw Original: Bica carried"
    ]


def scrape_tw(tmp_path, *extra):
    return cli.main(
        ["scrape", "--locale", "tw", "--line", "Original", "--delay", "0"]
        + ["-o", str(tmp_path / "dist"), *extra]
    )


def test_scrape_carries_a_stale_pod_with_previous(monkeypatch, tmp_path):
    session = FlakySession(tw_pages(), {RISTRETTO: 2})
    monkeypatch.setattr(cli, "make_session", lambda: session)
    write(tmp_path / "live" / "tw" / "capsules.json", LAST_WEEK)

    # The tiny fixture fails the minimum pod check; the file is written all the same.
    assert scrape_tw(tmp_path, "--previous", str(tmp_path / "live")) == 1
    doc = json.loads((tmp_path / "dist" / "tw" / "capsules.json").read_text())
    ristretto = doc["lines"]["Original"]["Espresso"]["Ristretto"]
    assert (ristretto["caffeine_mg"], ristretto["stale_since"]) == (125, doc["generated_at"][:10])


def test_scrape_without_previous_reports_the_failed_page(monkeypatch, tmp_path):
    session = FlakySession(tw_pages(), {RISTRETTO: 2})
    monkeypatch.setattr(cli, "make_session", lambda: session)

    assert scrape_tw(tmp_path, "--report", str(tmp_path / "report.md")) == 1
    report = (tmp_path / "report.md").read_text()
    assert "### Errors (1)" in report
    assert f"- {RISTRETTO}: " in report
    assert not (tmp_path / "dist").exists()
