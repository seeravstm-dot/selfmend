from __future__ import annotations

from decimal import Decimal

import pytest

from selfmend.shape import alike, digits, histogram, link_key, number, shape


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("$1,299.00", "1299.00"),
        ("1.299,00 \u20ac", "1299.00"),
        ("1 299,5 kr", "1299.5"),
        ("1\u00a0299 \u20bd", "1299"),
        ("CHF 1'299.95", "1299.95"),
        ("(1994)", "1994"),
        ("4.5", "4.5"),
        ("0", "0"),
        (".5 l", "5"),
        ("12,345,678", "12345678"),
    ],
)
def test_numbers_are_read_in_any_notation(text: str, value: str) -> None:
    assert number(text) == Decimal(value)


@pytest.mark.parametrize("text", ["", "free", "$10 $8", "9.2 (2.6M)"])
def test_a_text_without_exactly_one_number_has_no_value(text: str) -> None:
    assert number(text) is None
    assert digits(text) == ""


def test_shape_forgets_words_and_keeps_the_format() -> None:
    assert shape("Blue Mug, 12 cm") == shape("Red Vase, 7 mm")
    assert shape("$12.99") == shape("1.299,00 \u20ac") == "$9"
    assert shape("$12.99") != shape("12.99")
    assert shape("Set of 4") != shape("4.5")


def test_histograms_compare_mixtures_of_shapes() -> None:
    prices = histogram(["$1", "$20", "$3.50"])
    assert alike(prices, histogram(["9 kr", "11,50 kr"])) == pytest.approx(1)
    assert alike(prices, histogram(["Blue Mug", "Red Vase"])) == 0
    assert alike(prices, {}) == 0


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("https://a.example/p/60541", "https://a.example/product/60541-blue-mug?from=list"),
        ("/shop/blue-mug.html", "/catalogue/en/blue-mug/"),
        ("/title/tt0111161/", "/title/tt0111161/?ref_=chttp_t_1"),
    ],
)
def test_links_are_recognised_after_a_change_of_scheme(old: str, new: str) -> None:
    assert link_key(old) == link_key(new)
