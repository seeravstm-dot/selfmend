from __future__ import annotations

from selfmend.page import Page
from selfmend.selectors import field_selector, item_selector


def test_a_readable_class_wins_over_a_generated_one() -> None:
    page = Page("<div class='css-1x9kq2 card'>1</div><div class='css-1x9kq2 card'>2</div>")
    assert item_selector(page, page.select("div")) == ".card"


def test_a_lasting_attribute_wins_over_a_class() -> None:
    page = Page('<ul><li class="x" data-testid="item">1</li><li data-testid="item">2</li></ul>')
    assert item_selector(page, page.select("li")) == '[data-testid="item"]'


def test_the_parent_helps_when_the_tag_is_not_enough() -> None:
    page = Page("<nav><li>a</li></nav><ul class=list><li>1</li><li>2</li></ul>")
    selector = item_selector(page, page.select("ul li"))
    assert selector is not None
    assert [e.text for e in page.select(selector)] == ["1", "2"]


def test_a_field_selector_is_right_in_every_item() -> None:
    page = Page("<li><s>$9</s><b>$5</b></li><li><b>$7</b></li><li><b class=x>$8</b><s>$9</s></li>")
    items = page.select("li")
    pairs = [(item, page.select("b", item)[0]) for item in items]
    assert field_selector(page, pairs, items) == "b"


def test_items_without_the_field_stay_without_it() -> None:
    page = Page("<li><p>name</p><p class=off>-5%</p></li><li><p>other</p></li>")
    items = page.select("li")
    assert field_selector(page, [(items[0], page.select(".off")[0])], items) == ".off"


def test_odd_class_names_are_escaped() -> None:
    page = Page('<p class="md:w-1/2">1</p><p class="md:w-1/2">2</p><p>3</p>')
    wanted = page.select("p")[:2]
    selector = item_selector(page, wanted)
    assert selector is not None
    assert page.select(selector) == wanted


def test_no_selector_is_better_than_a_wrong_one() -> None:
    page = Page("<div><p>1</p><p>2</p><p>3</p></div>")
    first, _, last = page.select("p")
    assert item_selector(page, [first, last]) is None
