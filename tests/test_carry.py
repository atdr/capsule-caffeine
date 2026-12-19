import dataclasses
import json
import logging
from datetime import date

import pytest

from capsule_caffeine import cli, validate
from capsule_caffeine.carry import (
    RETENTION,
    UNLISTED_SINCE,
    PreviousBuild,
    carry_unlisted,
    large_lost_values,
    large_unlisted,
)
from capsule_caffeine.diff import compare, summary
from capsule_caffeine.document import entry_pod, market_document, pod_entry
from capsule_caffeine.merge import merge_markets
from capsule_caffeine.scrape import Pod, Range, scrape_market
from capsule_caffeine.site import market_page
from capsule_caffeine.validate import problems, schema_problems

NOW = "2026-11-23T06:00:00Z"
TODAY = date(2026, 11, 23)


def entry(pod_id, mg=70, **extra):
    return {
        "id": pod_id,
        "caffeine_mg": mg,
        "image_url": f"https://x/{pod_id}.png",
        "page_url": f"https://x/{pod_id}",
        **extra,
    }


def previous_doc(lines, locale="tw"):
    return {
        "schema": 2,
        "generated_at": "2026-11-16T06:00:00Z",
        "scraper": "2.1.4",
        "source": {"site": "nespresso.com", "language": "en", "locales": [locale]},
        "lines": lines,
    }


def pod(name, pod_id, mg=70):
    return Pod(name, pod_id, mg, f"https://x/{pod_id}.png", f"https://x/{pod_id}")


def market(*ranges):
    return {"Original": list(ranges)}


# Last week tw listed Ristretto, Lisbon Bica (also in Barista Creations) and a festive pod.
LAST_WEEK = previous_doc(
    {
        "Original": {
            "Espresso": {"Ristretto": entry("1000.80", 120), "Lisbon Bica": entry("7001.80")},
            "Barista Creations": {"Lisbon Bica": entry("7001.80")},
            "Festive": {"Maple Pecan": entry("7002.80", 60, caffeine_range_mg=[40, 80])},
        }
    }
)


def test_entry_pod_round_trips_a_market_entry():
    for found in (entry("7002.80", 60, caffeine_range_mg=[40, 80]), entry("7001.80", None)):
        assert pod_entry(entry_pod("Pod", found)) == found
    marked = entry("7001.80", unlisted_since="2026-11-16")
    assert pod_entry(entry_pod("Pod", marked)) == marked
    detailed = {**entry("7001.80", 120), "serving_ml": 25, "intensity": 10}
    assert pod_entry(entry_pod("Pod", detailed)) == detailed


def test_previous_build_finds_a_pod_by_id_page_or_name():
    previous = PreviousBuild(LAST_WEEK)
    bica = previous.find("Original", pod_id="7001.80")
    assert bica.pod.name == "Lisbon Bica"
    assert bica.ranges == ["Espresso", "Barista Creations"]
    assert previous.find("Original", page_url="https://x/7001.80") is bica
    assert previous.find("Original", pod_id="nope", name="Lisbon Bica") is bica
    assert previous.find("Vertuo", pod_id="7001.80") is None
    assert PreviousBuild().find("Original", name="Lisbon Bica") is None


def test_a_pod_gone_from_the_listing_is_kept_unchanged_and_marked(caplog):
    scraped = market(
        Range("capsule-range-espressos", "Espresso", [pod("Ristretto", "1000.80", 120)])
    )
    with caplog.at_level(logging.INFO, "capsule_caffeine"):
        carried = carry_unlisted("tw", scraped, PreviousBuild(LAST_WEEK), TODAY)
    doc = market_document("tw", carried, NOW)
    lines = doc["lines"]["Original"]

    assert schema_problems(doc) == []
    assert lines["Espresso"]["Ristretto"] == entry("1000.80", 120)
    # Back in every range it was in, unchanged apart from the date it left the listing.
    for range_name in ("Espresso", "Barista Creations"):
        assert lines[range_name]["Lisbon Bica"] == entry("7001.80", unlisted_since="2026-11-23")
    # A range the market no longer lists stays while it holds a kept pod.
    assert lines["Festive"]["Maple Pecan"] == entry(
        "7002.80", 60, caffeine_range_mg=[40, 80], unlisted_since="2026-11-23"
    )
    newly = [r.getMessage() for r in caplog.records if getattr(r, "kind", None) == "unlisted"]
    assert newly == [
        "tw Original: Lisbon Bica is no longer listed, kept as unlisted",
        "tw Original: Maple Pecan is no longer listed, kept as unlisted",
    ]


def test_a_kept_pod_keeps_its_date_until_the_retention_period_ends(caplog):
    since = "2026-08-24"
    previous = PreviousBuild(
        previous_doc({"Original": {"Espresso": {"Corto": entry("7003.80", unlisted_since=since)}}})
    )
    retention = RETENTION[UNLISTED_SINCE]

    def build(today):
        scraped = market(Range("espresso", "Espresso", [pod("Ristretto", "1000.80")]))
        return market_document("tw", carry_unlisted("tw", scraped, previous, today), NOW)

    last_day = date.fromisoformat(since) + retention - date.resolution
    kept = build(last_day)["lines"]["Original"]["Espresso"]["Corto"]
    assert kept["unlisted_since"] == since
    with caplog.at_level(logging.INFO, "capsule_caffeine"):
        dropped = build(last_day + date.resolution)
    assert set(dropped["lines"]["Original"]["Espresso"]) == {"Ristretto"}
    assert "tw Original: dropped Corto, not listed since 2026-08-24" in caplog.messages
    # About 3 months (D6 in #56).
    assert 89 <= retention.days <= 92


def test_a_pod_listed_again_loses_its_mark():
    previous = PreviousBuild(
        previous_doc(
            {
                "Original": {
                    "Espresso": {"Tokyo Lungo": entry("7004.80", unlisted_since="2026-10-27")}
                }
            }
        )
    )
    # Matched by id, so a renamed pod is not kept twice.
    scraped = market(Range("espresso", "Espresso", [pod("Tokyo Lungo Renamed", "7004.80", 75)]))
    doc = market_document("tw", carry_unlisted("tw", scraped, previous, TODAY), NOW)
    assert doc["lines"]["Original"] == {"Espresso": {"Tokyo Lungo Renamed": entry("7004.80", 75)}}


def test_without_a_previous_build_nothing_is_carried():
    scraped = market(Range("espresso", "Espresso", [pod("Ristretto", "1000.80")]))
    carried = carry_unlisted("tw", scraped, PreviousBuild(), TODAY)
    assert carried == market(Range("espresso", "Espresso", [pod("Ristretto", "1000.80")]))


def test_kept_pods_do_not_count_towards_the_minimum():
    listed = {f"Pod {i}": entry(f"{i}.80") for i in range(9)}
    kept = {f"Old {i}": entry(f"9{i}.80", unlisted_since="2026-11-16") for i in range(5)}
    doc = previous_doc({"Original": {"Espresso": {**listed, **kept}}})
    assert problems(doc) == ["Original: only 9 pods, expected at least 10"]


def test_merged_pod_is_unlisted_only_when_no_market_lists_it(caplog):
    range_map = {"Original": {"espresso": "Espresso", "festive-sg": "Limited Edition"}}
    tw = {
        "Original": [
            Range("espresso", "Espresso", [pod("Ristretto", "1000.80", 120)]),
            # Carried: tw no longer lists either pod, and its Festive range is gone.
            Range(None, "Festive", [_unlisted(pod("Lisbon Bica", "7001.80", 70), "2026-11-16")]),
            Range(None, "Espresso", [_unlisted(pod("Corto", "7003.80", 50), "2026-11-09")]),
        ]
    }
    sg = {
        "Original": [
            Range("espresso", "Espresso", [pod("Lisbon Bica", "7001.60", 75)]),
            Range("festive-sg", "Festive", [_unlisted(pod("Corto", "7003.60"), "2026-11-02")]),
        ]
    }
    with caplog.at_level(logging.WARNING, "capsule_caffeine"):
        doc = merge_markets({"tw": tw, "sg": sg}, NOW, range_map)
    lines = doc["lines"]["Original"]

    assert schema_problems(doc) == []
    # sg still lists Lisbon Bica; tw's figure and its place in available_in stay.
    bica = lines["Espresso"]["Lisbon Bica"]
    assert "unlisted_since" not in bica
    assert (bica["caffeine_mg"], bica["available_in"]) == (70, ["tw", "sg"])
    # Neither lists Corto: unlisted since the earlier date.
    assert lines["Espresso"]["Corto"]["unlisted_since"] == "2026-11-02"
    assert lines["Limited Edition"]["Corto"]["unlisted_since"] == "2026-11-02"
    # A vanished range with no shared name is not reported as unmapped.
    assert not [r for r in caplog.records if getattr(r, "kind", None) == "unmapped-range"]
    assert "Festive" not in lines


def _unlisted(found, since):
    found.unlisted_since = since
    return found


def test_diff_reads_a_kept_pod_as_unlisted_not_removed():
    old = previous_doc({"Original": {"Espresso": {"Bica": entry("1.80"), "Tokyo": entry("2.80")}}})
    old["lines"]["Original"]["Espresso"]["Tokyo"]["unlisted_since"] = "2026-10-27"
    new = json.loads(json.dumps(old))
    new["lines"]["Original"]["Espresso"]["Bica"]["unlisted_since"] = "2026-11-23"
    del new["lines"]["Original"]["Espresso"]["Tokyo"]["unlisted_since"]

    changes = compare(old, new)
    assert changes.unlisted == ["Original / Bica (70 mg, not listed since 2026-11-23)"]
    assert changes.relisted == ["Original / Tokyo (70 mg)"]
    assert not (changes.removed or changes.caffeine or changes.other)
    assert summary({"tw": changes}) == (
        "### tw\n\n**No longer listed**\n- Original / Bica (70 mg, not listed since 2026-11-23)"
        "\n\n**Listed again**\n- Original / Tokyo (70 mg)"
    )
    # Once the retention period ends the pod is removed, and says since when.
    expired = json.loads(json.dumps(new))
    del expired["lines"]["Original"]["Espresso"]["Bica"]
    assert compare(new, expired).removed == ["Original / Bica (70 mg, not listed since 2026-11-23)"]


def test_site_names_a_kept_pod_without_linking_its_page():
    doc = previous_doc(
        {"Original": {"Espresso": {"Bica": entry("1.80", unlisted_since="2026-11-16")}}}
    )
    html = market_page("tw", doc)
    assert 'Bica <span class="muted">(no longer listed since 2026-11-16)</span>' in html
    assert 'https://x/1.80"' not in html


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")


def scrape_tw(tmp_path, *extra):
    return cli.main(
        ["scrape", "--locale", "tw", "--line", "Original", "--delay", "0"]
        + ["-o", str(tmp_path / "dist"), *extra]
    )


def test_scrape_carries_pods_from_the_previous_build(original_tw, monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "make_session", lambda: original_tw)
    write(tmp_path / "live" / "tw" / "capsules.json", LAST_WEEK)

    # The tiny fixture fails the minimum pod check; the file is written all the same.
    assert scrape_tw(tmp_path, "--previous", str(tmp_path / "live")) == 1

    doc = json.loads((tmp_path / "dist" / "tw" / "capsules.json").read_text())
    espresso = doc["lines"]["Original"]["Espresso"]
    assert "unlisted_since" not in espresso["Ristretto"]
    assert "unlisted_since" not in espresso["Arpeggio"]
    assert espresso["Lisbon Bica"]["unlisted_since"] == doc["generated_at"][:10]
    assert set(doc["lines"]["Original"]) == {"Espresso", "Barista Creations", "Festive"}


def test_scrape_without_previous_is_unchanged(original_tw, monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "make_session", lambda: original_tw)
    scrape_tw(tmp_path)
    plain = json.loads((tmp_path / "dist" / "tw" / "capsules.json").read_text())
    # A first run: the directory is there, the market's file is not.
    (tmp_path / "live").mkdir()
    scrape_tw(tmp_path, "--previous", str(tmp_path / "live"))
    first = json.loads((tmp_path / "dist" / "tw" / "capsules.json").read_text())
    assert (
        first["lines"]
        == plain["lines"]
        == market_document("tw", scrape_market(original_tw, "tw", ["Original"]), NOW)["lines"]
    )


@pytest.mark.parametrize(
    "live",
    [
        None,
        "<html>Service Unavailable</html>",
        # A file holding null is broken, not a first run.
        "null",
        {"schema": 1},
        previous_doc({"Original": {"Espresso": {"Bica": entry("1.80")}}}, locale="sg"),
    ],
)
def test_scrape_refuses_a_previous_build_it_cannot_use(original_tw, monkeypatch, tmp_path, live):
    monkeypatch.setattr(cli, "make_session", lambda: original_tw)
    if live is not None:
        write(tmp_path / "live" / "tw" / "capsules.json", live)

    assert scrape_tw(tmp_path, "--previous", str(tmp_path / "live")) == 1
    # Refused before any page is fetched.
    assert original_tw.requests == []
    assert not (tmp_path / "dist").exists()


def eight_pods(listed):
    """Last week's Original line: Ristretto plus seven others, `listed` of them still listed."""
    names = ["Ristretto", "Bica", "Lungo", "Cortado", "Corto", "Doppio", "Lento", "Forte"]
    return PreviousBuild(
        previous_doc({"Original": {"Espresso": {n: entry(f"{i}.80") for i, n in enumerate(names)}}})
    ), [pod(n, f"{i}.80") for i, n in enumerate(names[:listed])]


def test_large_unlisted_trips_above_a_quarter_of_the_listed_pods():
    previous, scraped = eight_pods(5)  # 3 of 8 gone: 37%
    found = large_unlisted("tw", {"Original": [Range("espresso", "Espresso", scraped)]}, previous)
    assert len(found) == 1
    assert "tw Original: 3 of 8 listed pods are newly unlisted (38%, limit 25%)" in found[0]
    assert "Doppio, Forte, Lento" in found[0]


def test_large_unlisted_allows_exactly_a_quarter():
    previous, scraped = eight_pods(6)  # 2 of 8 gone: 25%, not more
    assert (
        large_unlisted("tw", {"Original": [Range("espresso", "Espresso", scraped)]}, previous) == []
    )


def test_large_unlisted_counts_only_pods_that_were_listed():
    # Four of the eight were already unlisted, so only one of four listed pods is newly gone,
    # and the pods that are still unlisted do not count again.
    doc = previous_doc(
        {
            "Original": {
                "Espresso": {
                    **{n: entry(f"{n}.80") for n in ("1", "2", "3", "4")},
                    **{n: entry(f"{n}.80", unlisted_since="2026-11-09") for n in "abcd"},
                }
            }
        }
    )
    scraped = [pod(n, f"{n}.80") for n in ("1", "2", "3")]
    ranges = {"Original": [Range("espresso", "Espresso", scraped)]}
    assert large_unlisted("tw", ranges, PreviousBuild(doc)) == []


def test_large_lost_values_trips_when_a_quarter_of_the_figures_go_null():
    previous, scraped = eight_pods(8)
    scraped = [
        dataclasses.replace(p, caffeine_mg=None) if i < 3 else p for i, p in enumerate(scraped)
    ]
    found = large_lost_values("tw", market(Range("espresso", "Espresso", scraped)), previous)
    assert found == [
        "tw Original: 3 of 8 caffeine values became null (38%, limit 25%): Bica, Lungo, Ristretto"
    ]


def test_large_lost_values_allows_a_quarter_and_ignores_pods_that_had_no_value():
    previous, scraped = eight_pods(8)
    two_lost = [
        dataclasses.replace(p, caffeine_mg=None) if i < 2 else p for i, p in enumerate(scraped)
    ]
    assert large_lost_values("tw", market(Range("e", "Espresso", two_lost)), previous) == []

    # A pod that had no value last week cannot lose one.
    names = ["Ristretto", "Bica", "Lungo", "Cortado", "Corto", "Doppio", "Lento", "Forte"]
    last_week = {n: entry(f"{i}.80", None if i < 3 else 70) for i, n in enumerate(names)}
    previous = PreviousBuild(previous_doc({"Original": {"Espresso": last_week}}))
    still_null = [pod(n, f"{i}.80", None if i < 3 else 70) for i, n in enumerate(names)]
    assert large_lost_values("tw", market(Range("e", "Espresso", still_null)), previous) == []


def test_scrape_fails_on_a_large_unlisting_unless_accepted(original_tw, monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "make_session", lambda: original_tw)
    # The fixture is too small for the minimum pod check, which would fail both runs by itself.
    monkeypatch.setitem(validate.MIN_PODS, "Original", 1)
    # Four listed pods last week, none of which the fixture lists now.
    names = ("Bica", "Lungo", "Cortado", "Corto")
    live = previous_doc({"Original": {"Espresso": {n: entry(f"{n}.80") for n in names}}})
    write(tmp_path / "live" / "tw" / "capsules.json", live)
    args = ("--previous", str(tmp_path / "live"), "--report", str(tmp_path / "r.md"))

    assert scrape_tw(tmp_path, *args) == 1
    report = (tmp_path / "r.md").read_text()
    assert "4 of 4 listed pods are newly unlisted" in report
    assert "not published without --accept-large-change" in report
    # The files are still written, so the run can be inspected.
    assert (tmp_path / "dist" / "tw" / "capsules.json").exists()

    assert scrape_tw(tmp_path, *args, "--accept-large-change") == 0
    report = (tmp_path / "r.md").read_text()
    assert "### Large changes since the previous build (1)" in report
    assert "not published without" not in report
