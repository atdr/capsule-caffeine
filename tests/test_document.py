from urllib.parse import quote

from capsule_caffeine.document import market_document
from capsule_caffeine.merge import (
    MergedPod,
    ambiguous_bases,
    canonical_range,
    disagrees,
    id_base,
    merge_markets,
    pod_key,
)
from capsule_caffeine.promotions import load_range_map
from capsule_caffeine.scrape import Pod, Range, scrape_market, tidy_name
from capsule_caffeine.validate import problems, schema_problems, stale_exceptions

NOW = "2026-10-24T12:00:00Z"


def pod(name, caffeine_mg=60, caffeine_range_mg=None, pod_id=None):
    slug = quote(name)
    # By default each name has its own id base, so only a name can match it.
    pod_id = pod_id or f"{name}.10"
    return Pod(
        name, pod_id, caffeine_mg, f"https://x/{slug}.png", f"https://x/{slug}", caffeine_range_mg
    )


def test_disagreement_respects_ranges():
    chosen = MergedPod("Lungo", 75, "", "")
    assert not disagrees(chosen, pod("Lungo", 44, (7, 80)))
    assert disagrees(chosen, pod("Lungo", 210, (120, 300)))
    assert disagrees(chosen, pod("Lungo", 80))


def test_market_document_keeps_market_ranges(original_tw):
    doc = market_document("tw", scrape_market(original_tw, "tw", ["Original"]), NOW)

    assert schema_problems(doc) == []
    assert doc["source"]["locales"] == ["tw"]
    # Special Offer is a promotion, and Ristretto is listed under Espresso too.
    assert set(doc["lines"]["Original"]) == {"Espresso"}
    assert doc["lines"]["Original"]["Espresso"]["Ristretto"]["caffeine_mg"] == 120
    assert doc["lines"]["Original"]["Espresso"]["Ristretto"]["serving_ml"] == 25
    assert doc["lines"]["Original"]["Espresso"]["Ristretto"]["intensity"] == 10
    # Arpeggio's page gives no volume, and its intensity of 0 means it is not rated.
    assert "serving_ml" not in doc["lines"]["Original"]["Espresso"]["Arpeggio"]
    assert "intensity" not in doc["lines"]["Original"]["Espresso"]["Arpeggio"]


def test_market_document_drops_only_promotions_that_repeat_other_ranges():
    range_map = {"Original": {"offer": None, "autumn": None, "espresso": "Espresso"}}
    market = {
        "Original": [
            Range("espresso", "Espresso", [pod("Ristretto")]),
            Range("offer", "Special Offer", [pod("Ristretto")]),
            Range("autumn", "Autumn Selection", [pod("Ristretto"), pod("Maple")]),
            # Only in promotions: neither may vanish.
            Range("offer", "Special Offer", [pod("Pecan")]),
            Range("autumn", "Autumn Selection", [pod("Pecan")]),
        ]
    }

    lines = market_document("tw", market, NOW, range_map)["lines"]["Original"]

    assert {r: list(p) for r, p in lines.items()} == {
        "Espresso": ["Ristretto"],
        "Autumn Selection": ["Ristretto", "Maple", "Pecan"],
        "Special Offer": ["Pecan"],
    }


def test_pod_key_ignores_case_and_marks():
    assert pod_key("Starbucks® Blonde Espresso Roast") == pod_key("STARBUCKS BLONDE ESPRESSO ROAST")
    assert pod_key("Coffee+ Ginseng") != pod_key("Coffee Ginseng")


def test_merge_markets():
    range_map = {"Pro": {"classic-b2b": "Classics", "new-b2b": None, "classics-b2b": "Classics"}}
    markets = {
        "tw": {
            "Pro": [
                Range(
                    "classic-b2b",
                    "Classic",
                    [pod(tidy_name("Ristretto 50 Capsule Box"), 95, pod_id="7001.10")],
                ),
                Range("new-b2b", "New", [pod("Amaretti", 1)]),
            ]
        },
        "sg": {
            "Pro": [
                Range(
                    "classics-b2b",
                    "Classics",
                    [pod("Ristretto", 90, (60, 120)), pod("Lungo", None)],
                ),
                Range("odd-b2b", "Odd One", [pod("Lungo", 70, (40, 100))]),
            ]
        },
    }

    doc = merge_markets(markets, NOW, range_map)
    pro = doc["lines"]["Pro"]

    assert schema_problems(doc) == []
    assert doc["source"] == {
        "site": "nespresso.com",
        "language": "en",
        "locales": ["tw", "sg"],
        "merged": True,
    }
    # Matched across markets by name; the first market's name and caffeine win.
    assert pro["Classics"]["Ristretto"]["caffeine_mg"] == 95
    assert pro["Classics"]["Ristretto"]["available_in"] == ["tw", "sg"]
    # A later market fills a missing value; an unmapped range keeps its own name.
    assert pro["Classics"]["Ristretto"].get("caffeine_range_mg") is None
    assert pro["Classics"]["Lungo"]["caffeine_mg"] == 70
    assert pro["Classics"]["Lungo"]["caffeine_range_mg"] == [40, 100]
    assert pro["Odd One"]["Lungo"]["available_in"] == ["sg"]
    # Promotions are dropped, so a pod found only there goes under Limited Edition.
    assert set(pro) == {"Classics", "Odd One", "Limited Edition"}
    assert pro["Limited Edition"]["Amaretti"]["caffeine_mg"] == 1


# Pairs from the 2026-11-16 build (#41): (line, tw name, tw id, sg name, sg id).
NAMED_DIFFERENTLY = [
    ("Original", "Ispirazione Arpeggio", "7928.80", "Arpeggio", "7928.60"),
    (
        "Original",
        "Ispirazione Arpeggio Decaffeinato",
        "7943.80",
        "Arpeggio Decaffeinato",
        "7943.60",
    ),
    ("Original", "Ispirazione Kazaar", "7972.80", "Kazaar", "7972.60"),
    ("Original", "Ispirazione Livanto", "7979.80", "Livanto", "7979.60"),
    ("Original", "Ispirazione Roma", "7985.80", "Roma", "7985.60"),
    ("Original", "Ispirazione Venezia", "7986.80", "Venezia", "7986.60"),
    ("Original", "Ispirazione Ristretto", "7987.80", "Ristretto", "7987.60"),
    (
        "Vertuo",
        "Blueberry Cheesecake Flavoured (Vertuo)",
        "7400.80",
        "Vertuo Blueberry Cheesecake Flavoured",
        "7400.60",
    ),
    (
        "Vertuo",
        "Crystal Spark Double Espresso",
        "7429.80",
        "Vertuo Crystal Spark Double Espresso",
        "7429.60",
    ),
    (
        "Vertuo",
        "Festive Brownie Hazelnut",
        "7200.80",
        "Vertuo Hazelnut Brownie Flavoured",
        "7200.60",
    ),
    ("Vertuo", "Nola Style Blend", "7073.10", "Blue Bottle NOLA Style Blend", "7073.60"),
    ("Vertuo", "Carafe Pour-Over Style Intense", "7006.80", "Carafe Pour-Over Style", "7006.60"),
]


def merged_pods(doc, line):
    return {name: entry for r in doc["lines"][line].values() for name, entry in r.items()}


def test_id_base_drops_the_market_suffix():
    assert id_base("7928.80") == id_base("7928.60") == "7928"
    assert id_base("7073.10") == "7073"
    assert id_base("7073") == "7073"


def test_merge_matches_pods_named_differently_by_id_base():
    markets = {"tw": {}, "sg": {}}
    for line, tw_name, tw_id, sg_name, sg_id in NAMED_DIFFERENTLY:
        markets["tw"].setdefault(line, [Range("r", "R")])[0].pods.append(
            pod(tw_name, 77, pod_id=tw_id)
        )
        markets["sg"].setdefault(line, [Range("r", "R")])[0].pods.append(
            pod(sg_name, None, pod_id=sg_id)
        )

    doc = merge_markets(markets, NOW, {"Original": {"r": "R"}, "Vertuo": {"r": "R"}})

    assert schema_problems(doc) == []
    for line, tw_name, _, _, _ in NAMED_DIFFERENTLY:
        # One pod under the first market's name, with its figure, in both markets.
        assert merged_pods(doc, line)[tw_name]["available_in"] == ["tw", "sg"]
        assert merged_pods(doc, line)[tw_name]["caffeine_mg"] == 77
    assert len(merged_pods(doc, "Original")) == 7
    assert len(merged_pods(doc, "Vertuo")) == 5


def test_merge_fills_a_missing_figure_through_the_id_base():
    markets = {
        "sg": {"Original": [Range("r", "R", [pod("Venezia", None, pod_id="7986.60")])]},
        "tw": {"Original": [Range("r", "R", [pod("Ispirazione Venezia", 77, pod_id="7986.80")])]},
    }

    pods = merged_pods(merge_markets(markets, NOW, {"Original": {"r": "R"}}), "Original")

    assert pods == {"Venezia": pods["Venezia"]}
    assert pods["Venezia"]["caffeine_mg"] == 77
    assert pods["Venezia"]["available_in"] == ["sg", "tw"]


def test_merge_falls_back_to_the_name_when_id_bases_differ():
    # The markets number these differently (#41).
    markets = {
        "tw": {
            "Original": [Range("r", "R", [pod("Cape Town Lungo", pod_id="7887.80")])],
            "Vertuo": [Range("r", "R", [pod("Stormio", pod_id="7088.80")])],
        },
        "sg": {
            "Original": [Range("r", "R", [pod("Cape Town Lungo", pod_id="7948.60")])],
            "Vertuo": [Range("r", "R", [pod("Stormio", pod_id="7040.60")])],
        },
    }

    doc = merge_markets(markets, NOW, {"Original": {"r": "R"}, "Vertuo": {"r": "R"}})

    assert merged_pods(doc, "Original")["Cape Town Lungo"]["available_in"] == ["tw", "sg"]
    assert merged_pods(doc, "Vertuo")["Stormio"]["available_in"] == ["tw", "sg"]


def test_merge_keeps_different_products_apart():
    markets = {
        "tw": {
            "Original": [
                Range("r", "R", [pod("Chiaro", pod_id="7001.80"), pod("Cosi", pod_id="7002.80")])
            ],
            "Vertuo": [Range("r", "R", [pod("Chiaro Vertuo", pod_id="7003.80")])],
        },
        "sg": {
            "Original": [
                # A different base and a different name: not the same product.
                Range("r", "R", [pod("India", pod_id="7004.60")]),
                # The same pod again in another range of the same market.
                Range("s", "S", [pod("India", pod_id="7004.60")]),
            ],
            # The same base in another line is not looked at.
            "Vertuo": [Range("r", "R", [pod("Chiaro", pod_id="7001.60")])],
        },
    }
    range_map = {"Original": {"r": "R", "s": "S"}, "Vertuo": {"r": "R"}}

    doc = merge_markets(markets, NOW, range_map)

    original = merged_pods(doc, "Original")
    assert {n: e["available_in"] for n, e in original.items()} == {
        "Chiaro": ["tw"],
        "Cosi": ["tw"],
        "India": ["sg"],
    }
    assert doc["lines"]["Original"]["S"] == {"India": original["India"]}
    assert set(merged_pods(doc, "Vertuo")) == {"Chiaro Vertuo", "Chiaro"}


def test_merge_never_joins_two_products_of_one_market_by_id_base():
    markets = {
        "tw": {"Original": [Range("r", "R", [pod("Kazaar", pod_id="7972.80")])]},
        "sg": {
            "Original": [
                Range("r", "R", [pod("Kazaar", pod_id="7972.60"), pod("Dark", pod_id="7972.61")])
            ]
        },
    }

    pods = merged_pods(merge_markets(markets, NOW, {"Original": {"r": "R"}}), "Original")

    assert pods["Kazaar"]["available_in"] == ["tw", "sg"]
    assert pods["Dark"]["available_in"] == ["sg"]


def test_merge_matches_an_ambiguous_base_by_name_whatever_the_order():
    # sg lists the other product of the base first; it must not take tw's Kazaar.
    markets = {
        "tw": {"Original": [Range("r", "R", [pod("Kazaar", 120, pod_id="7972.80")])]},
        "sg": {
            "Original": [
                Range(
                    "r",
                    "R",
                    [pod("Dark", 99, pod_id="7972.61"), pod("Kazaar", None, pod_id="7972.60")],
                )
            ]
        },
    }

    pods = merged_pods(merge_markets(markets, NOW, {"Original": {"r": "R"}}), "Original")

    assert pods["Kazaar"]["available_in"] == ["tw", "sg"]
    assert pods["Kazaar"]["caffeine_mg"] == 120
    assert pods["Dark"]["available_in"] == ["sg"]
    assert pods["Dark"]["caffeine_mg"] == 99


def test_merge_matches_a_base_shared_in_the_first_market_by_name():
    # tw uses one base for two products, so sg's second one must not join the first.
    markets = {
        "tw": {
            "Original": [
                Range(
                    "r",
                    "R",
                    [
                        pod("Ispirazione Roma", pod_id="7985.80"),
                        pod("Roma Lungo", pod_id="7985.81"),
                    ],
                )
            ]
        },
        "sg": {"Original": [Range("r", "R", [pod("Roma Lungo", 70, pod_id="7985.60")])]},
    }

    assert ambiguous_bases(markets) == {"Original": {"7985"}}
    pods = merged_pods(merge_markets(markets, NOW, {"Original": {"r": "R"}}), "Original")

    assert pods["Ispirazione Roma"]["available_in"] == ["tw"]
    assert pods["Roma Lungo"]["available_in"] == ["tw", "sg"]


def test_a_pod_listed_twice_does_not_make_its_base_ambiguous():
    twice = [
        Range("r", "R", [pod("Roma", pod_id="7985.80")]),
        Range("s", "S", [pod("Roma", pod_id="7985.80")]),
    ]
    markets = {
        "tw": {"Original": twice},
        "sg": {"Vertuo": [Range("r", "R", [pod("Roma", pod_id="7985.81")])]},
    }

    assert ambiguous_bases(markets) == {}


def test_merge_lets_a_third_market_match_either_name():
    markets = {
        "tw": {"Original": [Range("r", "R", [pod("Ispirazione Roma", pod_id="7985.80")])]},
        "sg": {"Original": [Range("r", "R", [pod("Roma", pod_id="7985.60")])]},
        # A different base, so only sg's name can find it.
        "hk": {"Original": [Range("r", "R", [pod("Roma", pod_id="8000.30")])]},
    }

    pods = merged_pods(merge_markets(markets, NOW, {"Original": {"r": "R"}}), "Original")

    assert list(pods) == ["Ispirazione Roma"]
    assert pods["Ispirazione Roma"]["available_in"] == ["tw", "sg", "hk"]


# Shanghai Lungo in the 2026-11-16 build (#40): tw says 60 mg, sg gives its 81 to 130 band.
SHANGHAI_TW = pod("Shanghai Lungo", 60, pod_id="7893.80")
SHANGHAI_SG = pod("Shanghai Lungo", 106, (81, 130), pod_id="7893.60")


def test_merge_prefers_a_specific_figure_over_a_band_in_either_order(caplog):
    for markets in (
        (
            {"sg": {"Original": [Range("r", "R", [SHANGHAI_SG])]}},
            {"tw": {"Original": [Range("r", "R", [SHANGHAI_TW])]}},
        ),
        (
            {"tw": {"Original": [Range("r", "R", [SHANGHAI_TW])]}},
            {"sg": {"Original": [Range("r", "R", [SHANGHAI_SG])]}},
        ),
    ):
        doc = merge_markets(markets[0] | markets[1], NOW, {"Original": {"r": "R"}})
        shanghai = merged_pods(doc, "Original")["Shanghai Lungo"]

        assert schema_problems(doc) == []
        assert shanghai["caffeine_mg"] == 60
        # A band means a midpoint, so it goes with the figure it replaced.
        assert "caffeine_range_mg" not in shanghai
    # The figure is outside the band, so both orders say so.
    assert [r.getMessage() for r in caplog.records] == [
        "Original Shanghai Lungo: 60 mg in tw, 81–130 mg earlier",
        "Original Shanghai Lungo: 81–130 mg in sg, 60 mg earlier",
    ]


def test_merge_keeps_the_first_of_two_specific_figures(caplog):
    markets = {
        "tw": {"Vertuo": [Range("r", "R", [pod("Stormio", 120, pod_id="7088.80")])]},
        "sg": {"Vertuo": [Range("r", "R", [pod("Stormio", 150, pod_id="7088.60")])]},
    }

    pods = merged_pods(merge_markets(markets, NOW, {"Vertuo": {"r": "R"}}), "Vertuo")

    assert pods["Stormio"]["caffeine_mg"] == 120
    assert [r.getMessage() for r in caplog.records] == [
        "Vertuo Stormio: 150 mg in sg, 120 mg earlier"
    ]


def test_merge_keeps_a_band_when_no_market_is_specific():
    markets = {
        "tw": {"Original": [Range("r", "R", [pod("Shanghai Lungo", None, pod_id="7893.80")])]},
        "sg": {"Original": [Range("r", "R", [SHANGHAI_SG])]},
        "hk": {"Original": [Range("r", "R", [pod("Shanghai Lungo", 50, (20, 80), "7893.30")])]},
    }

    pods = merged_pods(merge_markets(markets, NOW, {"Original": {"r": "R"}}), "Original")

    # The earliest band wins over a later one, as between two specific figures.
    assert pods["Shanghai Lungo"]["caffeine_mg"] == 106
    assert pods["Shanghai Lungo"]["caffeine_range_mg"] == [81, 130]
    assert pods["Shanghai Lungo"]["available_in"] == ["tw", "sg", "hk"]


def test_merge_takes_the_serving_from_the_pod_whose_figure_wins():
    sg = Pod("Stormio", "7088.60", 160, "https://x/s.png", "https://x/s", (120, 200), intensity=8)
    tw = Pod("Stormio", "7088.80", 120, "https://x/t.png", "https://x/t", serving_ml=230)
    hk = Pod("Stormio", "7088.30", 130, "https://x/h.png", "https://x/h", serving_ml=150)
    markets = {
        "sg": {"Vertuo": [Range("r", "R", [sg])]},
        "tw": {"Vertuo": [Range("r", "R", [tw])]},
        "hk": {"Vertuo": [Range("r", "R", [hk])]},
    }

    doc = merge_markets(markets, NOW, {"Vertuo": {"r": "R"}})
    stormio = merged_pods(doc, "Vertuo")["Stormio"]

    assert schema_problems(doc) == []
    # tw's specific figure replaces sg's band, and brings its volume; hk's does not replace it.
    assert (stormio["caffeine_mg"], stormio["serving_ml"]) == (120, 230)
    # sg rated it first, and tw does not rate it at all.
    assert stormio["intensity"] == 8


def test_merge_leaves_out_a_serving_no_market_gives():
    markets = {"tw": {"Original": [Range("r", "R", [pod("Roma", 70)])]}}
    roma = merged_pods(merge_markets(markets, NOW, {"Original": {"r": "R"}}), "Original")["Roma"]
    assert "serving_ml" not in roma
    assert "intensity" not in roma


def test_schema_rejects_a_zero_serving_or_intensity():
    for key in ("serving_ml", "intensity"):
        doc = format_document()
        doc["lines"]["Original"]["R"]["P"][key] = 0
        assert any(
            p.endswith(f"P/{key}: 0 is less than the minimum of 1") for p in schema_problems(doc)
        )


def test_problems_flags_thin_or_caffeine_free_data():
    lines = {"Original": {"Espresso": {f"Pod {i}": {} for i in range(3)}}}
    doc = {
        "schema": 2,
        "generated_at": NOW,
        "scraper": "2.0.0",
        "source": {"site": "nespresso.com", "language": "en", "locales": ["tw"]},
        "lines": lines,
    }
    for name in lines["Original"]["Espresso"]:
        lines["Original"]["Espresso"][name] = {
            "caffeine_mg": None,
            "image_url": "https://x/i.png",
            "page_url": "https://x/p",
        }

    assert problems(doc) == [
        "Original: only 3 pods, expected at least 10",
        "Original: 3 of 3 pods have no caffeine value",
    ]
    doc["schema"] = 1
    assert problems(doc) == ["schema: 2 was expected"]


def line_document(locales, merged=False, **lines):
    """A document with the given lines, each a list of caffeine values."""
    built = {
        line: {
            "Range": {
                f"Pod {i}": {
                    "caffeine_mg": mg,
                    "image_url": "https://x/i.png",
                    "page_url": "https://x/p",
                }
                for i, mg in enumerate(values)
            }
        }
        for line, values in lines.items()
    }
    doc = {
        "schema": 2,
        "generated_at": NOW,
        "scraper": "2.0.0",
        "source": {"site": "nespresso.com", "language": "en", "locales": locales},
        "lines": built,
    }
    if merged:
        doc["source"]["merged"] = True
    return doc


FIGURES = [60] * 12
NONE = [None] * 12


def test_problems_checks_each_line_not_the_whole_document():
    # 12 of 36 missing overall is under the limit, but a whole line has lost its figures.
    doc = line_document(["tw"], Original=FIGURES, Vertuo=FIGURES, Pro=NONE)
    assert problems(doc) == ["Pro: 12 of 12 pods have no caffeine value"]
    assert problems(line_document(["tw"], Original=FIGURES, Pro=[60] * 7 + [None] * 5)) == []


def test_problems_skips_a_known_exception_only_for_its_market():
    sg = line_document(["sg"], Original=FIGURES, Pro=NONE)
    assert problems(sg) == []
    assert stale_exceptions(sg) == []
    # The same state in tw, or in the merged file, is a failure.
    assert problems(line_document(["tw"], Original=FIGURES, Pro=NONE))
    assert problems(line_document(["tw", "sg"], merged=True, Original=FIGURES, Pro=NONE))
    # The exception covers the figures, not the pod count.
    assert problems(line_document(["sg"], Pro=[None] * 2)) == [
        "Pro: only 2 pods, expected at least 3"
    ]


def test_stale_exceptions_reports_an_excepted_line_that_gained_figures():
    doc = line_document(["sg"], Original=FIGURES, Pro=[None] * 11 + [60])
    assert problems(doc) == []
    assert len(stale_exceptions(doc)) == 1
    assert "KNOWN_WITHOUT_FIGURES" in stale_exceptions(doc)[0]


def format_document():
    return {
        "schema": 2,
        "generated_at": NOW,
        "scraper": "x",
        "source": {"site": "s", "language": "en", "locales": ["tw"]},
        "lines": {
            "Original": {
                "R": {
                    "P": {
                        "caffeine_mg": 1,
                        "image_url": "https://x/p.png",
                        "page_url": "https://x/p",
                    }
                }
            }
        },
    }


def test_schema_accepts_well_formed_formats():
    assert schema_problems(format_document()) == []


def test_schema_rejects_bad_date_time():
    doc = format_document()
    doc["generated_at"] = "yesterday"

    assert any(p.startswith("generated_at:") for p in schema_problems(doc))


def test_schema_rejects_bad_uri():
    doc = format_document()
    pod = doc["lines"]["Original"]["R"]["P"]
    pod["image_url"] = "nope"
    pod["page_url"] = "not a url"

    found = schema_problems(doc)
    assert any(p.endswith("image_url: 'nope' is not a 'uri'") for p in found)
    assert any("page_url" in p for p in found)


def test_every_sg_festive_slug_folds_into_limited_edition():
    range_map = load_range_map()
    live = {
        "Original": ["capsule-range-festive", "capsules-range-festive"],
        "Vertuo": [
            "capsule-range-festive-vertuo",
            "capsule-range-festive-vl",
            "capsule-range-festive2026-vl",
        ],
    }
    for line, slugs in live.items():
        for slug in slugs:
            festive = Range(slug, "Festive Coffees")
            assert canonical_range(line, festive, "sg", range_map) == "Limited Edition"
