![capsule-caffeine: caffeine in every Nespresso pod, logged to Apple Health](docs/images/banner.png)

# capsule-caffeine

[![CI](https://img.shields.io/github/actions/workflow/status/atdr/capsule-caffeine/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/atdr/capsule-caffeine/actions/workflows/ci.yml)
[![data build](https://img.shields.io/github/actions/workflow/status/atdr/capsule-caffeine/data.yml?style=flat-square&label=data%20build)](https://github.com/atdr/capsule-caffeine/actions/workflows/data.yml)
[![latest data](https://img.shields.io/github/v/release/atdr/capsule-caffeine?style=flat-square&filter=data-*&label=latest%20data)](https://atdr.github.io/capsule-caffeine/)
[![release](https://img.shields.io/github/v/release/atdr/capsule-caffeine?style=flat-square&filter=v*)](https://github.com/atdr/capsule-caffeine/releases/latest)
[![Shortcut on iCloud](https://img.shields.io/badge/Shortcut-iCloud-a98e6c?style=flat-square&logo=apple&logoColor=white)](https://www.icloud.com/shortcuts/18faaf7919cf40d6bf259d3824d66790)
[![Shortcut on RoutineHub](https://img.shields.io/badge/Shortcut-RoutineHub-a98e6c?style=flat-square&logo=apple&logoColor=white)](https://routinehub.co/shortcut/8103/)

The caffeine content of Nespresso pods, scraped weekly from nespresso.com and
[published as JSON](#data), with an Apple Shortcut that logs it to Health.

## Shortcut

[Nespresso Log](https://www.icloud.com/shortcuts/18faaf7919cf40d6bf259d3824d66790)
(also on [RoutineHub](https://routinehub.co/shortcut/8103/)) logs a pod's
caffeine to the Health app. Pick the machine, range and pod, say how many pods,
and it logs the total with a notification showing the pod. When you add it, it
asks for a market: `tw` (Taiwan), `sg` (Singapore) or `merged` (both,
experimental). It reads the [published data](#data), so it picks up new pods
without updating. Run it with a date as input to log a pod after the fact.

Pods that Nespresso publishes no caffeine figure for are not logged. If the data
ever moves to a new format, the Shortcut asks you to update it rather than
logging wrong numbers.

The Shortcut is generated from [`shortcut.py`](capsule_caffeine/shortcut.py),
and each release attaches an unsigned build. Shortcuts only imports signed
files, and signing needs a Mac logged into iCloud, so to build your own:

```sh
scripts/sign-shortcut.sh            # the latest release's build, signed as "Nespresso Log.shortcut"
scripts/sign-shortcut.sh --local    # or build from this checkout
scripts/sign-shortcut.sh --upload   # also attach the signed file to the release
```

The original Shortcuts
([single pod](https://www.icloud.com/shortcuts/4f33796a6ad24dd3aa20773b33eba3a2),
[multiple pods](https://www.icloud.com/shortcuts/dd5f8b82081341c0bc7250667eca1da0))
read data pinned to the `v1.1` and `v1.0` tags. They keep working, but their
data is no longer updated.

## Running the scraper

Requires [uv](https://docs.astral.sh/uv/).

```sh
uv run capsule-caffeine -v scrape          # all markets and lines, into dist/
uv run capsule-caffeine scrape --locale tw --line Vertuo
uv run capsule-caffeine scrape --report warnings.md  # warnings as Markdown
uv run capsule-caffeine scrape --previous live/  # carry pods from live/
uv run capsule-caffeine scrape --previous live/ --accept-large-change
uv run capsule-caffeine diff old-dist/ dist/   # release notes; exit 1 when changed
uv run capsule-caffeine site dist/ -o site/    # static site for GitHub Pages
```

A run writes one `dist/<market>/capsules.json` per market, keeping that market's
own ranges. The defaults are `tw` and `sg`, the English-language markets that
publish caffeine content. `au`, `hk`, `my` and `nz` run the same site but give
no caffeine values; `uk`, `us`, `ca` and `ie` run a different site. With several
markets it also writes `dist/merged/capsules.json`. That file is experimental:
pods are matched by name across markets, and ranges are renamed through
[`ranges.json`](capsule_caffeine/ranges.json), which also marks the promotions
to hide. It is not a whitelist: a new range slug is still published under the
site's name, and shows up as a warning until it is classified there.
`--report warnings.md` also writes every warning and error of the run to a
Markdown file, with errors and what needs action listed first and the steady
state collapsed, and `--github-annotations` prints a `::error::` or
`::warning::` line for each of those.

Every file follows [schema 2](capsule_caffeine/capsules.schema.json):

```json
{
  "schema": 2,
  "generated_at": "2026-10-24T12:00:00Z",
  "scraper": "2.0.0",
  "source": { "site": "nespresso.com", "language": "en", "locales": ["tw"] },
  "lines": {
    "Vertuo": {
      "Espresso": {
        "Double Espresso Dolce": {
          "id": "7034.80",
          "caffeine_mg": 115,
          "serving_ml": 80,
          "intensity": 5,
          "image_url": "https://www.nespresso.com/ecom/medias/…/320.png",
          "page_url": "https://www.nespresso.com/tw/en/order/capsules/vertuo/…"
        }
      }
    }
  }
}
```

`caffeine_mg` is `null` when the product page gives no value. Where a page gives
a range (sg does, for example "120 – 300mg per cup"), `caffeine_range_mg` holds
`[low, high]` and `caffeine_mg` is its midpoint. `serving_ml` is the volume the
figure is stated for, when the page gives one next to it (tw does, for example
"115mg/80ml"; sg gives none). `intensity` is Nespresso's rating, left out for
pods the site does not rate, such as flavoured and milk recipe ones. In the
merged file, any market's specific figure is preferred over a band's midpoint,
and `serving_ml` comes with the figure it belongs to. A file that fails the
checks (schema, a minimum number of listed pods per line, at most half missing
caffeine) makes the run exit with an error.

A pod that leaves a market's listing is not dropped at once, since people still
have it at home and seasonal pods often come back. With `--previous live/`, a
build laid out like `dist/` (usually the live site), a pod the listing no longer
names is kept as it was, in the ranges it was in, with `unlisted_since` set to
the date of the first build that missed it. It is dropped 3 months after that
date, and loses the mark if it is listed again. In the merged file a pod is
unlisted only when no market lists it. Without `--previous`, nothing is kept.
`diff` reports these pods under "No longer listed" and "Listed again", and under
"Removed" only once they are dropped.

If more than 25% of a market line's listed pods go unlisted in one build (and
the line had at least 4), that looks like a partial listing page and not a real
delisting. The run then fails after writing its files, naming the pods in the
report, so nothing is published. The same holds when more than 25% of a line's
caffeine values from the previous build come back null, as a changed product
page would read. `--accept-large-change` turns either into a warning, for when
Nespresso really did change a range.

A product page that fails is tried once more at the end of the scrape. If it
fails again while the listing still names the pod, the pod is kept from
`--previous` with its earlier figure, marked `stale_since` with the date of the
first build that could not read the page. It is dropped 4 weeks after that date,
and loses the mark once the page reads again. If more than 3 pages of a line (or
5%, if that is more) fail twice, or there is no `--previous`, the run fails and
names the pages. A pod the previous build does not have is left out with a
warning. A listing page that fails still fails the run. In the merged file a pod
is stale when its figure comes from a stale pod. `diff` reports these pods under
"Page unreadable, figure carried forward" and "Page read again".

`site` copies each `capsules.json` next to a plain table of names, caffeine
figures, serving sizes and intensities, linking to the Nespresso product pages,
with no images or product descriptions. An unlisted pod is not linked, since its
page may be gone, and says since when it is no longer listed. A stale pod is
linked and says since when its page could not be read.

A `status.json` in the build directory is published at the site root and shown
on the home page as "Last checked" and "Last changed". The home page also links
the dated data releases as the change history.

Scraped data is a build output and is not committed to this repository. Tests
run offline against hand-made pages: `uv run pytest`.

See this Gist for
[a sample of the JSON](https://gist.github.com/atdr/5212cdd48e77021c0786561fb2063c86)
found on the Nespresso site if you're interested in extending the scraper.

## Data

A [weekly workflow](.github/workflows/data.yml) scrapes with the latest code
release and, when the data has changed, publishes it to GitHub Pages:

- `https://atdr.github.io/capsule-caffeine/<market>/capsules.json` (`tw`, `sg`,
  `merged`) always holds the latest data, with a readable table at
  `https://atdr.github.io/capsule-caffeine/<market>/`.
- Each change is also kept as a
  [`data-YYYY-MM-DD` release](https://github.com/atdr/capsule-caffeine/releases?q=data-)
  with the files attached as `<market>-capsules.json` and notes on what changed,
  for anyone who wants to pin a version. These are never marked as the latest
  release. The home page links them as the change history.

Every successful run also refreshes `status.json` at the site root, changed data
or not, and the home page shows it:

```json
{"checked_at": "2026-12-21T05:20:00Z", "changed_at": "2026-12-14T05:21:07Z", "scraper": "2.2.1"}
```

`checked_at` is when the scrape ran, `changed_at` when the data last changed,
and `scraper` the code release that checked it. A `checked_at` more than a week
old means the weekly run is failing. The `capsules.json` files are not rewritten
when nothing changed, so their `generated_at` is the date of the last change (or
of the last code release, which republishes them).

A new code release rebuilds the site. Pages has to be set to deploy from GitHub
Actions once:
`gh api -X POST repos/atdr/capsule-caffeine/pages -f build_type=workflow`.

## Releases

The scraper is versioned by
[release-please](https://github.com/googleapis/release-please) from conventional
commit messages, which also write `CHANGELOG.md`. Don't edit either by hand.
Data is not versioned with the code.

## Thanks

To everyone who kept this going in their forks:
[DEEJCUK](https://github.com/DEEJCUK/capsule-caffeine) for Vertuo support and a
sturdier standalone scraper, which inspired this one;
[edspc](https://github.com/edspc/capsule-caffeine) and
[yuejunfeng0909](https://github.com/yuejunfeng0909/capsule-caffeine) for data
refreshes and Singapore support; and
[wiebecommajonas](https://github.com/wiebecommajonas) and
[indiamai](https://github.com/indiamai) for their contributions here. The
Shortcut's parameter check uses action definitions extracted by
[shortcutkit](https://github.com/frontboat/shortcutkit) (MIT).

## License

The code in this repository (the scraper) is released under the
[MIT License](LICENSE).

Data produced by the scraper is not covered by that license. It holds product
information scraped from the Nespresso website, which this project does not own
and cannot license. Nespresso is a trademark of Société des Produits Nestlé
S.A.; this project is not affiliated with or endorsed by Nestlé.
