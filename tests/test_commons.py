"""The Commons search: the licence rule keeps public domain and CC0 only, and the identity, reject and size gates drop
what they guard against. No network: the API answer is a fixture shaped like Commons' own."""

import io
import json

import pytest

from photocuration.commons import cli, credit, free, search


@pytest.mark.parametrize("name,code", [("Public domain", "pd"), ("CC0", "cc0"), ("CC0 1.0", ""), ("PD-old", ""), ("No restrictions", "")])
def test_the_licence_rule_keeps_public_domain_and_cc0(name, code):
    assert free(name, code)


@pytest.mark.parametrize(
    "name,code",
    [
        ("CC BY-SA 4.0", "cc-by-sa-4.0"),
        ("CC BY 4.0", "cc-by-4.0"),
        ("CC BY-SA 3.0", ""),
        ("GFDL", "gfdl"),
        ("", ""),  # unknown is not permission
        (None, None),
        ("Public domain", "cc-by-sa-4.0"),  # a short name that disagrees with its code is not trusted
        ("Copyrighted free use", ""),
    ],
)
def test_the_licence_rule_rejects_everything_else(name, code):
    assert not free(name, code)


def page(title, licence="Public domain", code="pd", width=2000, mime="image/jpeg", cats="", desc="", artist="Franz Eugen Köhler"):
    meta = {
        "LicenseShortName": {"value": licence},
        "License": {"value": code},
        "Artist": {"value": f'<a href="//x">{artist}</a>'},
        "Categories": {"value": cats},
        "ImageDescription": {"value": desc},
        "DateTimeOriginal": {"value": "1887"},
    }
    return {
        "title": f"File:{title}",
        "imageinfo": [
            {
                "mime": mime,
                "width": width,
                "height": 3000,
                "url": f"https://upload.wikimedia.org/x/{title}",
                "descriptionurl": f"https://commons.wikimedia.org/wiki/File:{title.replace(' ', '_')}",
                "extmetadata": meta,
            }
        ],
    }


PAGES = [
    page("Cannabis sativa - Koehler plate.jpg", cats="Cannabis sativa|Koehler's Medizinal-Pflanzen"),
    page("Hemp field.jpg", licence="CC BY-SA 4.0", code="cc-by-sa-4.0", cats="Cannabis sativa"),  # licence
    page("Hemp mystery.jpg", licence="", code="", cats="Cannabis sativa"),  # unknown licence
    page("Cable car in Rio.jpg", cats="Aerial tramways"),  # identity: the search ranked it, it is not the plant
    page("Cannabis eruption atlas plate.jpg", cats="Cannabis|Dermatitis"),  # a clinical atlas, not a plant
    page("Cannabis sativa small.jpg", width=400),  # size
    page("Cannabis sativa.svg", mime="image/svg+xml"),  # format
    page("Cannabis sativa CC0 field.jpg", licence="CC0", code="cc0", width=4000, artist="unknown"),
]


def fake(pages=PAGES):
    seen = []

    def get(params):
        seen.append(params)
        return {"query": {"pages": pages}}

    return get, seen


def test_only_the_right_free_wide_plant_survives():
    get, seen = fake()
    kept, dropped = search.candidates("Cannabis sativa Koehler", binomial="Cannabis sativa", get=get)
    assert [c["title"] for c in kept] == ["Cannabis sativa CC0 field.jpg", "Cannabis sativa - Koehler plate.jpg"]  # widest first
    assert dropped == {"format": 1, "licence": 2, "identity": 1, "reject": 1, "size": 1}
    assert {c["licence"] for c in kept} == {"CC0", "Public domain"}
    p = seen[0]
    assert p["generator"] == "search" and p["gsrnamespace"] == 6 and "extmetadata" in p["iiprop"]


def test_each_candidate_carries_licence_author_credit_and_source_and_no_alt():
    get, _ = fake()
    kept, _ = search.candidates("Cannabis sativa", binomial="Cannabis sativa", get=get)
    plate = kept[1]
    assert plate["author"] == "Franz Eugen Köhler"  # the HTML link stripped
    assert plate["credit"] == "Franz Eugen Köhler, Cannabis sativa - Koehler plate, 1887. Public domain, via Wikimedia Commons."
    assert plate["source"].startswith("https://commons.wikimedia.org/wiki/File:")
    assert plate["evidence"] == "cannabis sativa in title"
    assert kept[0]["author"] == "Unknown author"
    assert all("alt" not in c for c in kept)  # a person writes the alt after looking


def test_a_category_narrows_the_search():
    assert search.query("Koehler", ["Category:Cannabis sativa"]) == 'Koehler incategory:"Cannabis sativa"'


def test_the_credit_line_drops_a_date_too_long_to_be_one():
    assert credit("A. Painter", "Hemp", "x" * 60, "CC0") == "A. Painter, Hemp. CC0, via Wikimedia Commons."


def test_the_cli_prints_and_writes(tmp_path):
    get, seen = fake()
    out, path = io.StringIO(), tmp_path / "c.json"
    code = cli(["Cannabis sativa", "--binomial", "Cannabis sativa", "--limit", "1", "--category", "Cannabis sativa", "--json", str(path)], get=get, out=out)
    assert code == 0
    text = out.getvalue()
    assert "1. Cannabis sativa CC0 field.jpg" in text and "credit" in text and "dropped format 1, licence 2" in text
    assert json.loads(path.read_text())["candidates"][0]["licence"] == "CC0"
    assert 'incategory:"Cannabis sativa"' in seen[0]["gsrsearch"]


def test_the_cli_says_so_when_nothing_qualifies():
    get, _ = fake([PAGES[1]])
    assert cli(["hemp"], get=get, out=io.StringIO()) == 1


def test_the_user_agent_names_the_project_not_a_person():
    assert search.USER_AGENT.startswith("photo-curation/") and "@" not in search.USER_AGENT
