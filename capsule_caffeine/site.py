"""A static site from a build: each market's capsules.json plus a plain HTML table.

The pages show facts only (names, caffeine, serving size, intensity, a link to the
product page), so no images, descriptions or Nespresso branding are copied onto them.
"""

import json
import shutil
from html import escape
from importlib.resources import files
from pathlib import Path

INDEX = "index.html"
SCHEMA = "capsules.schema.json"
# Written by the data workflow on every successful run, changed data or not.
STATUS = "status.json"
REPO = "https://github.com/atdr/capsule-caffeine"
# The dated data releases, each with the notes of what changed.
HISTORY = f"{REPO}/releases?q=data-"

STYLE = """
:root { color-scheme: light dark; --fg: #1d1d1f; --bg: #fff; --muted: #6e6e73; --rule: #d2d2d7; }
@media (prefers-color-scheme: dark) {
  :root { --fg: #f5f5f7; --bg: #1c1c1e; --muted: #a1a1a6; --rule: #3a3a3c; }
}
body { font: 16px/1.5 system-ui, sans-serif; color: var(--fg); background: var(--bg);
  max-width: 48rem; margin: 0 auto; padding: 1rem; }
a { color: inherit; }
table { width: 100%; border-collapse: collapse; margin-bottom: 2rem; }
th, td { text-align: left; padding: 0.25rem 0.5rem 0.25rem 0;
  border-bottom: 1px solid var(--rule); }
td.mg { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
caption { text-align: left; font-weight: 600; padding: 0.5rem 0; }
footer, .muted { color: var(--muted); font-size: 0.875rem; }
"""

DISCLAIMER = (
    "Caffeine figures are scraped from nespresso.com and may be wrong or out of date; "
    "check the product page before relying on them. Nespresso is a trademark of "
    "Société des Produits Nestlé S.A. This project is not affiliated with or endorsed by Nestlé, "
    "and the data is not covered by the project's MIT License."
)


def page(title: str, body: str) -> str:
    return (
        '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{escape(title)}</title>\n<style>{STYLE}</style>\n</head>\n<body>\n{body}"
        f"<footer><p>{escape(DISCLAIMER)}</p>"
        f'<p>Built by <a href="{REPO}">capsule-caffeine</a>.</p></footer>\n</body>\n</html>\n'
    )


def caffeine(pod: dict) -> str:
    if pod["caffeine_mg"] is None:
        return "unknown"
    if low_high := pod.get("caffeine_range_mg"):
        low, high = (f"{v:g}" for v in low_high)
        return f"{pod['caffeine_mg']} mg ({low} to {high})"
    return f"{pod['caffeine_mg']} mg"


def serving(pod: dict) -> str:
    """`80 ml`, or nothing when the page gives no volume for the figure."""
    return f"{pod['serving_ml']} ml" if pod.get("serving_ml") else ""


def intensity(pod: dict) -> str:
    """The intensity rating, or nothing for a pod the site does not rate."""
    return str(pod["intensity"]) if pod.get("intensity") else ""


def pod_cell(name: str, pod: dict) -> str:
    """The pod's name, linked to its product page while the market still lists it, and
    marked when its figure is carried from an earlier build."""
    if since := pod.get("unlisted_since"):
        # The product page of a pod that has left the listing may be gone.
        return f'{escape(name)} <span class="muted">(no longer listed since {escape(since)})</span>'
    link = f'<a href="{escape(pod["page_url"])}">{escape(name)}</a>'
    if since := pod.get("stale_since"):
        # Still listed, but its figure is from a build before this date.
        return f'{link} <span class="muted">(page unreadable since {escape(since)})</span>'
    return link


def market_page(name: str, document: dict) -> str:
    sections = []
    for line, ranges in sorted(document["lines"].items()):
        rows = "".join(
            f"<tr><td>{escape(range_name)}</td><td>{pod_cell(pod_name, pod)}</td>"
            f'<td class="mg">{escape(caffeine(pod))}</td>'
            f'<td class="mg">{escape(serving(pod))}</td>'
            f'<td class="mg">{escape(intensity(pod))}</td></tr>\n'
            for range_name, pods in sorted(ranges.items())
            for pod_name, pod in sorted(pods.items())
        )
        sections.append(
            f"<table>\n<caption>{escape(line)}</caption>\n"
            '<tr><th>Range</th><th>Pod</th><th class="mg">Caffeine per pod</th>'
            '<th class="mg">Serving</th><th class="mg">Intensity</th></tr>\n'
            f"{rows}</table>\n"
        )
    locales = ", ".join(document["source"]["locales"])
    merged = " (experimental merge)" if document["source"].get("merged") else ""
    body = (
        f"<h1>Capsule caffeine: {escape(name)}</h1>\n"
        f'<p class="muted">From nespresso.com ({escape(locales)}){merged}, '
        f"{escape(document['generated_at'])}. "
        '<a href="capsules.json">capsules.json</a></p>\n' + "".join(sections)
    )
    return page(f"Capsule caffeine: {name}", body)


def status_line(status: dict | None) -> str:
    """When the data was last checked and last changed, from the build's status.json."""
    if not status:
        return ""
    parts = [
        f"{label} {escape(str(status[key]))}."
        for label, key in (("Last checked", "checked_at"), ("Last changed", "changed_at"))
        if status.get(key)
    ]
    return f'<p class="muted">{" ".join(parts)}</p>\n' if parts else ""


def home_page(markets: dict[str, dict], status: dict | None = None) -> str:
    items = "".join(
        f'<li><a href="{escape(name)}/">{escape(name)}</a>'
        f"{' (experimental)' if doc['source'].get('merged') else ''}, "
        f"{escape(doc['generated_at'])}"
        f' (<a href="{escape(name)}/capsules.json">json</a>)</li>\n'
        for name, doc in sorted(markets.items())
    )
    body = (
        "<h1>Capsule caffeine</h1>\n"
        "<p>Caffeine per Nespresso pod, by market, refreshed from nespresso.com.</p>\n"
        f"{status_line(status)}"
        f"<ul>\n{items}</ul>\n"
        f'<p class="muted">Files follow <a href="{SCHEMA}">schema 2</a>. '
        f'<a href="{escape(HISTORY)}">Change history</a>: a dated release for each change, '
        "with its notes and files.</p>\n"
    )
    return page("Capsule caffeine", body)


def remove_stale_markets(out: Path, current) -> None:
    """Drop markets left from an earlier build, so a deploy can't serve old data.

    Only directories holding nothing but this module's own output are removed.
    """
    generated = {"capsules.json", INDEX}
    for market in out.iterdir():
        if not market.is_dir() or market.name in current:
            continue
        contents = list(market.iterdir())
        if contents and {f.name for f in contents} <= generated:
            for f in contents:
                f.unlink()
            market.rmdir()


def copy_status(build_dir: Path | None, out: Path) -> dict | None:
    """Publish the build's status.json at the site root and return it, or drop an old one."""
    source = build_dir / STATUS if build_dir else None
    target = out / STATUS
    if source is None or not source.is_file():
        target.unlink(missing_ok=True)
        return None
    status = json.loads(source.read_text(encoding="utf-8"))
    if not target.exists() or not source.samefile(target):
        shutil.copyfile(source, target)
    return status if isinstance(status, dict) else None


def build_site(builds: dict[str, Path], out: Path, build_dir: Path | None = None) -> None:
    """Write <out>/<name>/{capsules.json,index.html} per build, plus a home page and the schema.

    A status.json in `build_dir` is published at the root and shown on the home page.
    """
    markets = {}
    for name, path in builds.items():
        markets[name] = json.loads(path.read_text(encoding="utf-8"))
        (out / name).mkdir(parents=True, exist_ok=True)
        if not (out / name / path.name).exists() or not path.samefile(out / name / path.name):
            shutil.copyfile(path, out / name / path.name)
        (out / name / INDEX).write_text(market_page(name, markets[name]), encoding="utf-8")
    remove_stale_markets(out, markets.keys())
    (out / SCHEMA).write_text(
        files("capsule_caffeine").joinpath(SCHEMA).read_text(encoding="utf-8"), encoding="utf-8"
    )
    status = copy_status(build_dir, out)
    (out / INDEX).write_text(home_page(markets, status), encoding="utf-8")
