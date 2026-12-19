"""Building schema v2 documents (`capsules.json`) from scraped markets."""

from importlib.metadata import version

from .promotions import is_promotion, load_range_map
from .scrape import Pod, Range

SCHEMA_VERSION = 2


def pod_entry(pod: Pod) -> dict:
    entry = {
        "id": pod.id,
        "caffeine_mg": pod.caffeine_mg,
        "image_url": pod.image_url,
        "page_url": pod.page_url,
    }
    if pod.caffeine_range_mg:
        entry["caffeine_range_mg"] = list(pod.caffeine_range_mg)
    if pod.serving_ml:
        entry["serving_ml"] = pod.serving_ml
    if pod.intensity:
        entry["intensity"] = pod.intensity
    if pod.unlisted_since:
        entry["unlisted_since"] = pod.unlisted_since
    if pod.stale_since:
        entry["stale_since"] = pod.stale_since
    return entry


def entry_pod(name: str, entry: dict) -> Pod:
    """The Pod a market file's entry was built from: the inverse of `pod_entry`."""
    low_high = entry.get("caffeine_range_mg")
    return Pod(
        name=name,
        # Market files always have one; it is optional only for the merged file.
        id=entry.get("id") or name,
        caffeine_mg=entry["caffeine_mg"],
        image_url=entry["image_url"],
        page_url=entry["page_url"],
        caffeine_range_mg=tuple(low_high) if low_high else None,
        serving_ml=entry.get("serving_ml"),
        intensity=entry.get("intensity"),
        unlisted_since=entry.get("unlisted_since"),
        stale_since=entry.get("stale_since"),
    )


def document(lines: dict[str, dict], locales: list[str], generated_at: str, **source) -> dict:
    return {
        "schema": SCHEMA_VERSION,
        "generated_at": generated_at,
        "scraper": version("capsule-caffeine"),
        "source": {"site": "nespresso.com", "language": "en", "locales": locales, **source},
        "lines": lines,
    }


def market_document(
    locale: str, market: dict[str, list[Range]], generated_at: str, range_map: dict | None = None
) -> dict:
    """One market, keeping its own range names. A pod may sit in several ranges.

    A promotion (Special Offer) whose pods all sit in regular ranges only repeats them,
    so it is left out. Others, such as a seasonal selection, stay as the market has them.
    """
    range_map = load_range_map() if range_map is None else range_map
    lines = {}
    for line, ranges in market.items():
        line_ranges: dict[str, dict] = {}
        regular = {
            pod.name for r in ranges if not is_promotion(line, r.slug, range_map) for pod in r.pods
        }
        for range_ in ranges:
            if is_promotion(line, range_.slug, range_map) and all(
                pod.name in regular for pod in range_.pods
            ):
                continue
            pods = line_ranges.setdefault(range_.name, {})
            for pod in range_.pods:
                pods.setdefault(pod.name, pod_entry(pod))
        lines[line] = line_ranges
    return document(lines, [locale], generated_at)
