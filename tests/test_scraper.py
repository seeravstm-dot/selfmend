from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from decimal import Decimal
from pathlib import Path

import pytest

from selfmend import CannotMendError, FieldSpec, Scraper, SelfmendError, Spec
from selfmend.bench import false_alarms, measure
from selfmend.scraper import read_plain

MUGS = [
    (f"{colour} {thing}", Decimal(1000 + 137 * i) / 100)
    for i, (colour, thing) in enumerate(
        (c, t) for c in ("Blue", "Red", "Matte") for t in ("Mug", "Bowl", "Vase", "Jug")
    )
]
Goods = Sequence[tuple[str, Decimal]]


def old(goods: Goods) -> str:
    cards = "".join(
        f'<li class="card"><h3><a href="/p/{i}00">{n}</a></h3><em class="price">${p}</em></li>'
        for i, (n, p) in enumerate(goods, 1)
    )
    return f"<ul>{cards}</ul>"


def new(goods: Goods) -> str:
    rows = "".join(
        f'<tr><td>{i}. <a href="/item/{i}00-x">{n}</a><td class="css-9k2x1">{p} EUR<td>In stock'
        for i, (n, p) in enumerate(goods, 1)
    )
    return f"<table>{rows}</table>"


def spec(**fields: FieldSpec) -> Spec:
    standard = {
        "title": FieldSpec(select="h3"),
        "price": FieldSpec(select=".price", type="number"),
        "url": FieldSpec(select="a@href"),
    }
    return Spec(name="shop", item=".card", fields=standard | fields)


Make = Callable[..., Scraper]


@pytest.fixture
def shop(tmp_path: Path) -> Make:
    def make(given: Spec | None = None) -> Scraper:
        return Scraper(given or spec(), memory=tmp_path / "memory")

    return make


def titles(records: Sequence[Mapping[str, object]]) -> list[object]:
    return [record["title"] for record in records]


def test_a_redesign_is_repaired(shop: Make) -> None:
    shop().parse(old(MUGS), "https://a.example/")
    result = shop().parse(new(MUGS[3:]), "https://a.example/")
    assert titles(result.records) == [name for name, _ in MUGS[3:]]
    assert [record["price"] for record in result.records] == [price for _, price in MUGS[3:]]
    assert result.records[0]["url"] == "https://a.example/item/100-x"
    assert result.plan.item == "tr"


def test_the_repair_is_remembered(shop: Make) -> None:
    shop().parse(old(MUGS))
    shop().parse(new(MUGS))
    again = shop().parse(new(MUGS[::-1]))
    assert again.repairs == []
    assert len(again.records) == len(MUGS)


def test_a_site_may_switch_between_two_designs(shop: Make) -> None:
    for page in (old, new, old, new):
        result = shop().parse(page(MUGS))
        assert titles(result.records) == [name for name, _ in MUGS]
    assert result.repairs == []


def test_one_moved_field_leaves_the_others_alone(shop: Make) -> None:
    shop().parse(old(MUGS))
    page = old(MUGS).replace('class="price"', 'class="amount"')
    result = shop().parse(page)
    assert [repair.field for repair in result.repairs] == ["price"]
    assert result.plan.fields["title"].selector == "h3"


def test_a_selector_that_matches_the_wrong_thing_is_noticed(shop: Make) -> None:
    shop().parse(old(MUGS))
    # `.price` still matches in every card, but it is a button now.
    page = old(MUGS).replace('<em class="price">', '<button class="price">Buy</button><em>')
    result = shop().parse(page)
    assert [record["price"] for record in result.records] == [price for _, price in MUGS]


def test_a_column_that_changed_its_meaning_is_noticed(shop: Make) -> None:
    """`.by` still holds words, but materials instead of makers."""

    makers = ["Klint", "Nord", "Osaka"]

    def page(by: str, extra: str) -> str:
        return "".join(
            f"<li class=card><h3>{name}</h3><a href=/p/{i}00>x</a><i class=price>${price}</i>"
            f"<p class=by>{by.split()[i % 3]}</p>{extra.format(makers[i % 3])}</li>"
            for i, (name, price) in enumerate(MUGS)
        )

    given = spec(maker=FieldSpec(select=".by"))
    shop(given).parse(page("Klint Nord Osaka", ""))
    result = shop(given).parse(page("Clay Oak Brass", "<p>{}</p>"))
    assert [record["maker"] for record in result.records[:3]] == ["Klint", "Nord", "Osaka"]


def test_a_label_in_place_of_a_value_is_noticed(shop: Make) -> None:
    """The shape alone would pass: some items said `ask` before, now all say `hide`."""

    def page(link: str) -> str:
        return "".join(
            f"<li class=card><h3>{name}</h3><i class=price>${price}</i><a href=/p/{i}00>"
            f"{link if link or i % 3 == 0 else f'{i} comments'}</a><u>{i} comments</u></li>"
            for i, (name, price) in enumerate(MUGS, 1)
        )

    given = spec(talk=FieldSpec(select="a"))
    shop(given).parse(page("").replace("></a>", ">ask</a>"))
    result = shop(given).parse(page("hide"))
    assert result.records[0]["talk"] == "1 comments"


def test_a_sale_is_not_a_redesign(shop: Make) -> None:
    """All prices change, and the known ones are struck out right next to the new ones."""
    shop().parse(old(MUGS))
    page = "".join(
        f'<li class="card"><h3><a href="/p/{i}00">{n}</a></h3><s>${p}</s><em class="price">'
        f"${p / 2:.2f}</em></li>"
        for i, (n, p) in enumerate(MUGS, 1)
    )
    result = shop().parse(page)
    assert result.repairs == []
    assert result.records[0]["price"] == Decimal("5.00")


def test_a_field_that_is_gone_is_refused(shop: Make) -> None:
    shop().parse(old(MUGS))
    page = "".join(
        f"<div class=x><h2>{n}</h2><a href='/p/{i}00'>More</a></div>"
        for i, (n, _) in enumerate(MUGS, 1)
    )
    with pytest.raises(CannotMendError, match="price"):
        shop().parse(page)
    result = shop().parse(page, partial=True)
    assert titles(result.records) == [name for name, _ in MUGS]
    assert result.records[0]["price"] is None
    assert "price" in result.refused


def test_a_refused_page_is_not_learned(shop: Make) -> None:
    shop().parse(old(MUGS))
    scraper = shop()
    scraper.parse("<p>Please log in</p>", partial=True)
    assert shop().memory == scraper.memory
    assert shop().memory.runs == 1


def test_a_wrong_field_is_worse_than_none(shop: Make) -> None:
    """Prices are gone and a member price took their place. Known titles give it away."""
    shop().parse(old(MUGS))
    page = new([(name, price * 3 + 1) for name, price in MUGS])
    with pytest.raises(CannotMendError, match="price"):
        shop().parse(page)


def test_an_optional_field_may_disappear(shop: Make) -> None:
    given = spec(price=FieldSpec(select=".price", type="number", required=False))
    shop(given).parse(old(MUGS))
    page = "".join(
        f"<div class=x><h2>{n}</h2><a href='/p/{i}00'>More</a></div>"
        for i, (n, _) in enumerate(MUGS, 1)
    )
    result = shop(given).parse(page)
    assert result.records[0]["price"] is None


def test_the_first_page_has_to_match_the_spec(shop: Make) -> None:
    with pytest.raises(SelfmendError, match="matches nothing on the first page"):
        shop().parse(new(MUGS))
    page = old(MUGS).replace('class="price"', "")
    with pytest.raises(SelfmendError, match="price matches nothing"):
        shop().parse(page)


def test_product_pages_are_judged_together(shop: Make) -> None:
    given = Spec(
        name="detail",
        item="body",
        fields={
            "title": FieldSpec(select="h1"),
            "price": FieldSpec(select="#price", type="number"),
            "page": FieldSpec(select="@page"),
        },
    )

    def pages(template: str) -> list[tuple[str, str]]:
        return [
            (template.format(n=n, p=p), f"https://a.example/{i}") for i, (n, p) in enumerate(MUGS)
        ]

    shop(given).parse_pages(pages("<h1>{n}</h1><b id=price>${p}</b><p>Free delivery over $50</p>"))
    result = shop(given).parse_pages(
        pages("<div class=top>Sale -20%</div><div class=name>{n}</div><p>Only <i>{p} EUR</i></p>")
    )
    assert titles(result.records) == [name for name, _ in MUGS]
    assert [record["price"] for record in result.records] == [price for _, price in MUGS]
    assert result.records[3]["page"] == "https://a.example/3"


def test_several_list_pages_become_one_result(shop: Make) -> None:
    pages = [(new(MUGS[:6]), ""), (new(MUGS[6:]), "")]
    shop().parse(old(MUGS))
    result = shop().parse_pages(pages)
    assert titles(result.records) == [name for name, _ in MUGS]
    assert len({repair.field for repair in result.repairs}) == len(result.repairs)


def test_plain_selectors_never_repair() -> None:
    assert read_plain(spec(), new(MUGS)) == []
    assert len(read_plain(spec(), old(MUGS))) == len(MUGS)


def test_a_damaged_memory_is_reported(tmp_path: Path) -> None:
    (tmp_path / "shop.json").write_text("{", encoding="utf-8")
    with pytest.raises(SelfmendError, match="damaged"):
        Scraper(spec(), memory=tmp_path)


def test_random_redesigns_are_never_repaired_wrongly() -> None:
    score = measure(15, 0.8, start=5000)
    assert score.counts["wrong"] == 0
    assert score.share("right") > 0.9
    assert score.plain["right"] < 0.1 * score.total


def test_removed_fields_are_not_replaced_by_decoys() -> None:
    assert measure(12, 0.5, drop=True, start=5000).counts["wrong"] == 0


def test_new_products_are_not_a_redesign() -> None:
    assert false_alarms(12, start=5000) == 0


def test_small_numbers_do_not_match_by_accident(shop: Make) -> None:
    """`4 hours ago` holds known numbers, but it is not the number of comments."""
    talk = [4, 12, 7, 31, 2, 19, 5, 8, 23, 11, 3, 16]

    def page(numbers: Sequence[int], template: str) -> str:
        rows = zip(MUGS, numbers, talk[::-1], strict=True)
        return "".join(template.format(n=n, c=c, h=h) for (n, _), c, h in rows)

    given = Spec(
        name="talk",
        item="li",
        fields={"title": FieldSpec(select="b"), "talk": FieldSpec(select="i")},
    )
    shop(given).parse(page(talk, "<li><b>{n}</b><i>{c} comments</i></li>"))
    later = [n * 5 for n in talk]
    template = "<li><b>{n}</b><i>hide</i><u>{h} hours ago</u><s>{c} comments</s></li>"
    result = shop(given).parse(page(later, template))
    assert [record["talk"] for record in result.records] == [f"{n} comments" for n in later]
