from __future__ import annotations

import pytest

from selfmend.errors import SelfmendError
from selfmend.page import Page, looks_generated, tokens


@pytest.mark.parametrize(
    "name", ["css-1x9kq2", "sc-bdVaJa", "Card_title__3kP9z", "sc-b85248f1-6", "x7Tkq9"]
)
def test_names_made_by_a_build_tool(name: str) -> None:
    assert looks_generated(name)


@pytest.mark.parametrize("name", ["price", "product-card", "card__title", "btn-lg", "h2", "Title"])
def test_names_made_by_a_person(name: str) -> None:
    assert not looks_generated(name)


def test_a_random_word_is_known_by_its_neighbour() -> None:
    assert looks_generated("hgjcbi", ["sc-c7e5f54-8", "hgjcbi", "cli-title"])
    assert not looks_generated("banner", ["banner", "wide"])


def test_equal_elements_fall_into_one_group() -> None:
    cards = "".join(f"<li class='{c}'><b>{c}</b></li>" for c in ("card", "card is-new", "card"))
    page = Page(f"<ul>{cards}</ul><p><b>other</b></p>")
    sizes = {tuple(str(e.text_content()) for e in group) for group in page.groups}
    assert ("card", "card is-new", "card") in sizes


def test_one_odd_card_does_not_split_a_field() -> None:
    page = Page("<ul><li class=a><b>1</b></li><li class='a hot'><b>2</b></li></ul>")
    assert ["1", "2"] in [[e.text for e in group if e.tag == "b"] for group in page.groups]


def test_tokens_know_names_labels_and_parents() -> None:
    page = Page(
        '<div class="productCard"><i>Brand:</i><b class="maker-name css-1x9kq2">K</b></div>'
    )
    found = tokens(page.select("b")[0])
    assert {"<b>", "maker", "name", "label:brand", "^product", "^card"} <= found
    assert not any("kq" in token for token in found)


def test_links_are_absolute() -> None:
    page = Page('<a href="../p/1">x</a>', "https://a.example/list/2")
    assert page.value(page.select("a")[0], "href") == "https://a.example/p/1"


def test_joined_pages_become_a_list_of_bodies() -> None:
    pages = [Page(f'<h1>{n}</h1><a href="buy">b</a>', f"https://a.example/{n}/") for n in "12"]
    joined = Page.join(pages)
    bodies = joined.select("body")
    assert [str(b.text_content()) for b in bodies] == ["1b", "2b"]
    assert joined.value(bodies[1], "page") == "https://a.example/2/"
    assert joined.value(joined.select("a")[0], "href") == "https://a.example/1/buy"


@pytest.mark.parametrize("html", ["", "   ", "<!-- nothing -->"])
def test_an_empty_page_is_an_error(html: str) -> None:
    with pytest.raises(SelfmendError, match="empty"):
        Page(html)


def test_a_bad_selector_is_an_error() -> None:
    with pytest.raises(SelfmendError, match="bad CSS selector"):
        Page("<p>x</p>").select("p[")


def test_a_declared_encoding_does_not_matter_for_decoded_text() -> None:
    page = Page('<?xml version="1.0" encoding="windows-1251"?><p>\u0446\u0435\u043d\u0430</p>')
    assert page.select("p")[0].text == "\u0446\u0435\u043d\u0430"
