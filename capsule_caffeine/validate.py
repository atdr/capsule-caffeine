"""Checks a document must pass before it is published."""

import json
from importlib import resources

from jsonschema import Draft202012Validator

# Well below the counts seen in October 2026; a drop under these means a broken page.
MIN_PODS = {"Original": 10, "Vertuo": 10, "Pro": 3}
MAX_MISSING_CAFFEINE = 0.5
# Lines a market is known to publish no caffeine figures for at all (the sg Pro product pages have
# no CAFFEINE section). Per market files report only what their market publishes, so these stay
# null there; `merged` carries the figures. Remove an entry when `stale_exceptions` flags it.
KNOWN_WITHOUT_FIGURES = {("sg", "Pro")}


def load_schema() -> dict:
    return json.loads(resources.files(__package__).joinpath("capsules.schema.json").read_text())


def schema_problems(document: dict) -> list[str]:
    # Without a format checker jsonschema treats `format` as an annotation only. It also skips a
    # format whose helper library is missing (rfc3339-validator for date-time, rfc3986-validator
    # for uri), so both are declared dependencies and tests cover each format.
    validator = Draft202012Validator(
        load_schema(), format_checker=Draft202012Validator.FORMAT_CHECKER
    )
    return [
        f"{'/'.join(map(str, e.absolute_path)) or '(root)'}: {e.message}"
        for e in validator.iter_errors(document)
    ]


def problems(document: dict) -> list[str]:
    """Everything wrong with `document`; empty when it is fit to publish."""
    found = schema_problems(document)
    if found:
        return found

    market = market_name(document)
    for line, ranges in document["lines"].items():
        # Pods carried from the previous build were checked then, and counting them would hide
        # a listing page that came back short.
        pods = {n: p for n, p in line_pods(ranges).items() if "unlisted_since" not in p}
        min_pods = MIN_PODS.get(line, 1)
        if len(pods) < min_pods:
            found.append(f"{line}: only {len(pods)} pods, expected at least {min_pods}")
        if (market, line) in KNOWN_WITHOUT_FIGURES:
            continue
        missing = sum(1 for pod in pods.values() if pod["caffeine_mg"] is None)
        # Per line, so a line that loses every figure is noticed however healthy the rest is.
        if pods and missing / len(pods) > MAX_MISSING_CAFFEINE:
            found.append(f"{line}: {missing} of {len(pods)} pods have no caffeine value")
    return found


def market_name(document: dict) -> str:
    """ "merged" for the merged file, the locale for a single market file, else an empty string."""
    source = document["source"]
    if source.get("merged"):
        return "merged"
    locales = source["locales"]
    return locales[0] if len(locales) == 1 else ""


def line_pods(ranges: dict) -> dict:
    return {name: pod for range_pods in ranges.values() for name, pod in range_pods.items()}


def stale_exceptions(document: dict) -> list[str]:
    """Known exceptions that no longer apply because the line now has figures."""
    market = market_name(document)
    return [
        f"{line}: has caffeine figures now, remove ({market!r}, {line!r}) "
        "from KNOWN_WITHOUT_FIGURES"
        for line, ranges in document["lines"].items()
        if (market, line) in KNOWN_WITHOUT_FIGURES
        and any(pod["caffeine_mg"] is not None for pod in line_pods(ranges).values())
    ]
