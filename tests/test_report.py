import logging

from capsule_caffeine import cli
from capsule_caffeine.report import Collector, annotations, markdown
from capsule_caffeine.scrape import DOMAIN

from .conftest import product_page

log = logging.getLogger("capsule_caffeine.test")


def collected(*records):
    collector = Collector()
    log.addHandler(collector)
    try:
        for kind, message in records:
            log.warning("%s", message, extra={"kind": kind} if kind else {})
    finally:
        log.removeHandler(collector)
    return collector.warnings


def test_markdown_is_none_without_warnings():
    assert markdown([]) == "## Scrape warnings\n\nNone.\n"


def test_markdown_opens_what_needs_action_and_collapses_the_rest():
    found = collected(
        ("unmapped-range", "Unmapped Original range capsule-range-x ('X') in sg"),
        ("no-caffeine", "No caffeine value for Maple"),
        ("no-caffeine", "No caffeine value for Oak"),
        (None, "Something else"),
    )
    text = markdown(found)
    assert "4 in all." in text
    assert "### Unmapped ranges (1)\n\nAdd each slug to `ranges.json`." in text
    assert "- Unmapped Original range capsule-range-x ('X') in sg" in text
    assert "<summary>Pods with no caffeine value (2)</summary>" in text
    assert "### Pods with no caffeine value" not in text
    assert "### Other warnings (1)" in text


def test_annotations_cover_only_what_needs_action():
    found = collected(
        ("unmapped-range", "100% unmapped\nsecond line"),
        ("no-caffeine", "No caffeine value for Maple"),
    )
    assert annotations(found) == ["::warning title=Unmapped ranges::100%25 unmapped%0Asecond line"]


def test_errors_get_their_own_kind_and_an_error_annotation():
    collector = Collector()
    log.addHandler(collector)
    try:
        log.warning("tw: no caffeine value", extra={"kind": "no-caffeine"})
        log.error("tw: only 3 pods", extra={"kind": "no-caffeine"})
    finally:
        log.removeHandler(collector)
    text = markdown(collector.warnings)
    assert "### Errors (1)" in text
    assert "- tw: only 3 pods" in text
    assert "Other warnings" not in text
    assert annotations(collector.warnings) == ["::error title=Errors::tw: only 3 pods"]


def test_scrape_writes_the_report(original_tw, monkeypatch, tmp_path, capsys):
    original_tw.pages[f"{DOMAIN}/p/arpeggio"] = product_page("ARPEGGIO", ["Net weight"])
    monkeypatch.setattr(cli, "make_session", lambda: original_tw)
    report = tmp_path / "out" / "warnings.md"

    # The tiny fixture fails the minimum pod check, which does not stop the report.
    status = cli.main(
        ["scrape", "--locale", "tw", "--line", "Original", "--delay", "0", "-o", str(tmp_path)]
        + ["--report", str(report), "--github-annotations"]
    )

    assert status == 1
    text = report.read_text(encoding="utf-8")
    assert "<summary>Pods with no caffeine value (1)</summary>" in text
    assert f"No caffeine value for Arpeggio ({DOMAIN}/p/arpeggio)" in text
    assert "### Errors (1)" in text
    assert capsys.readouterr().out == (
        "::error title=Errors::tw: Original: only 2 pods, expected at least 10\n"
    )
    assert not [
        h for h in logging.getLogger("capsule_caffeine").handlers if isinstance(h, Collector)
    ]


def test_scrape_without_report_writes_nothing_extra(original_tw, monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "make_session", lambda: original_tw)
    cli.main(
        ["scrape", "--locale", "tw", "--line", "Original", "--delay", "0", "-o", str(tmp_path)]
    )
    assert sorted(p.name for p in tmp_path.iterdir()) == ["tw"]
