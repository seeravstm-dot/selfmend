from __future__ import annotations

from selfmend import affix
from selfmend.shape import digits, normal

FILMS = ["The Godfather", "Se7en", "12 Angry Men", "Alien", "Heat", "Up"]


def test_a_rank_in_front_is_cut() -> None:
    values = [f"{i}. {film}" for i, film in enumerate(FILMS, 1)]
    cut = affix.best(values, normal, {normal(film) for film in FILMS})
    assert [affix.strip(cut, value) for value in values] == FILMS


def test_a_label_in_front_is_cut() -> None:
    values = [f"Made by: {name}" for name in ("Klint", "Fjord", "Osaka", "Nord", "Petit")]
    cut = affix.best(values, normal, {"klint", "osaka", "petit"})
    assert [affix.strip(cut, value) for value in values] == [
        "Klint",
        "Fjord",
        "Osaka",
        "Nord",
        "Petit",
    ]


def test_votes_behind_a_rating_are_cut_with_their_brackets() -> None:
    values = ["9.3 (2.8M)", "9.2 (1.9M)", "8.1 (856K)", "8.0 (31K)"]
    cut = affix.best(values, digits, {"9.20", "8.10", "8.00"})
    assert [affix.strip(cut, value) for value in values] == ["9.3", "9.2", "8.1", "8.0"]


def test_nothing_is_cut_without_proof() -> None:
    values = [f"{i}. {film}" for i, film in enumerate(FILMS, 1)]
    assert affix.best(values, normal, {"something", "else", "entirely"}) is None


def test_nothing_is_cut_from_values_that_are_right() -> None:
    values = ["$10", "$20", "$30", "$40"]
    assert affix.best(values, digits, {"10.00", "20.00"}) is None
