"""One shop, endless redesigns.

The same products are rendered by a designer who picks a layout, a vocabulary, a
way of naming classes, a price format and a set of decoys at random: a member
price next to the price, a number of reviews next to the rating. It gives the
benchmark a truth to compare with: the products themselves.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from decimal import Decimal
from html import escape
from urllib.parse import quote

from selfmend.scraper import FieldSpec, Spec

_LOOKS = ("Blue", "Stoneware", "Speckled", "Walnut", "Matte", "Ribbed", "Smoked", "Linen", "Copper")
_THINGS = (
    "Mug",
    "Teapot",
    "Bowl",
    "Vase",
    "Plate",
    "Jug",
    "Lamp",
    "Tray",
    "Candle Holder",
    "Clock",
)
_SIZES = ("", " XL", " Mini", " No. 2", " 25 cm", " Set of 4")
_STUFF = ("Clay", "Solid Oak", "Recycled Glass", "Brass", "Bone China", "Cast Iron")
_MAKERS = ("Atelier Nord", "Klint", "Osaka Works", "Casa Verde", "Fjord & Co", "Maison Petit")


@dataclass(frozen=True, slots=True)
class Product:
    number: int
    title: str
    maker: str
    price: Decimal
    rating: Decimal

    @property
    def slug(self) -> str:
        return "-".join(self.title.lower().replace(".", "").split())


def catalogue(seed: int, size: int = 24) -> list[Product]:
    rng = random.Random(f"catalogue {seed}")
    names = [f"{a} {b}{c}" for a in _LOOKS for b in _THINGS for c in _SIZES]
    return [
        Product(
            number=rng.randrange(1000, 99999),
            title=name,
            maker=rng.choice(_MAKERS),
            price=Decimal(rng.randrange(900, 180_000, 5)) / 100,
            rating=Decimal(rng.randrange(28, 51)) / 10,
        )
        for name in rng.sample(names, size)
    ]


def restock(products: list[Product], share_kept: float, seed: int) -> list[Product]:
    """The same shop later: some products stayed, the rest are new. Prices moved for a few."""
    rng = random.Random(f"restock {seed}")
    kept = rng.sample(products, round(len(products) * share_kept))
    names = {p.title for p in products}
    fresh = [p for p in catalogue(seed + 7919, 60) if p.title not in names]
    mixed = kept + fresh[: len(products) - len(kept)]
    rng.shuffle(mixed)
    return mixed


_VOCABULARY = {
    "item": ("card", "product", "tile", "item", "goods", "entry"),
    "title": ("title", "name", "heading", "product-name", "caption"),
    "price": ("price", "amount", "cost", "price-now", "current-price"),
    "maker": ("brand", "maker", "vendor", "manufacturer", "by"),
    "rating": ("rating", "score", "stars", "review-score"),
    "old": ("old-price", "was", "price-before", "strike"),
    "badge": ("badge", "label", "flag"),
    "button": ("button", "add", "buy", "cta"),
    "member": ("member-price", "club", "loyalty", "price-club"),
    "reviews": ("reviews", "votes", "review-count", "opinions"),
    "sku": ("sku", "code", "article-no", "ref"),
    "stuff": ("material", "made-of", "category", "series"),
    "box": ("body", "info", "content", "meta", "wrap"),
}


# Page, card, text, accent, font.
_PALETTES = (
    ("#ffffff", "#f6f7f9", "#1c2330", "#0b63ce", "system-ui, sans-serif"),
    ("#faf6ef", "#ffffff", "#3b2f24", "#b4532a", "Georgia, serif"),
    ("#12151c", "#1d222d", "#e8ebf1", "#6fd3a8", "'Segoe UI', sans-serif"),
    ("#f1f5f0", "#ffffff", "#20332a", "#2d7a4f", "Verdana, sans-serif"),
)


class Designer:
    def __init__(self, seed: int, *, drop: str | None = None) -> None:
        """`drop` is a field this design no longer shows."""
        self.rng = rng = random.Random(f"design {seed}")
        self.scheme = rng.choice(("plain", "bem", "module", "generated", "none"))
        self.layout = rng.choice(("grid", "rows", "list", "table"))
        self.money = rng.choice(("${0}", "{0} \u20ac", "EUR {0}", "\u00a3{0}", "{0} kr"))
        self.continental = "\u20ac" in self.money or "kr" in self.money
        self.path = rng.choice(("/p/{n}", "/p/{n}", "/product/{n}-{s}", "/shop/{s}.html"))
        self.words = {role: rng.choice(names) for role, names in _VOCABULARY.items()}
        self.order = ["title", "maker", "price", "rating"]
        self.order += [
            role for role in ("member", "reviews", "sku", "stuff") if rng.random() < 0.35
        ]
        self.order = [role for role in self.order if role != drop]
        rng.shuffle(self.order)
        self.tags = {
            "title": rng.choice(("h2", "h3", "div", "strong", "p")),
            "maker": rng.choice(("span", "div", "p", "small")),
            "price": rng.choice(("span", "div", "p", "b")),
            "rating": rng.choice(("span", "div", "em")),
            **{
                role: rng.choice(("span", "div", "p"))
                for role in ("member", "reviews", "sku", "stuff")
            },
        }
        self.boxed = rng.random() < 0.5
        self.labels = rng.random() < 0.3
        self.microdata = rng.random() < 0.2
        self.old_price = rng.random() < 0.6
        self.badge = rng.random() < 0.5
        self.related = rng.random() < 0.5
        self.link_around = rng.random() < 0.4
        self.look = rng.choice(_PALETTES)
        self.round = rng.choice((0, 6, 14))
        self.columns = rng.choice((3, 4))
        self._names: dict[str, str] = {}

    def name(self, role: str) -> str:
        """The class of a role, always the same within one design."""
        if role not in self._names:
            word = self.words.get(role, role)
            hashed = "".join(self.rng.choices("abcdefghkmnpqrstvwxz0123456789", k=5)) + "7x"
            block = self.words["item"]
            self._names[role] = {
                "plain": word,
                "bem": block if role == "item" else f"{block}__{word}",
                "module": f"{block.title()}_{word.replace('-', '')}__{hashed}",
                "generated": f"css-{hashed}",
                "none": word if role in ("item", "price") else "",
            }[self.scheme]
        return self._names[role]

    def _open(self, tag: str, role: str, extra: str = "") -> str:
        name = self.name(role)
        given = f' class="{name}"' if name else ""
        return f"<{tag}{given}{extra}>"

    def amount(self, value: Decimal) -> str:
        text = f"{value:,.2f}"
        if self.continental:
            text = text.translate(str.maketrans(",.", ".,"))
        return self.money.format(text)

    def href(self, product: Product) -> str:
        return self.path.format(n=product.number, s=product.slug)

    def style(self) -> str:
        page, card, text, accent, font = self.look

        def css(role: str) -> str:
            name = self.name(role)
            return f".{name}" if name else f"main {self.tags.get(role, 'article')}"

        picture = quote(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 160 90">'
            f'<rect width="160" height="90" fill="{accent}" opacity=".18"/>'
            f'<path d="M58 30h36v26a12 12 0 0 1-12 12h-12a12 12 0 0 1-12-12z M94 36h8a8 8 0 0 1 0 '
            f'18h-8" fill="none" stroke="{accent}" stroke-width="4"/></svg>'
        )
        across = "display:grid;gap:14px;grid-template-columns"
        flow = {
            "grid": f"main section{{{across}:repeat({self.columns},1fr)}}",
            "rows": f".{self.name('row')}{{{across}:repeat(5,1fr);margin-bottom:14px}}",
            "list": f"main ul{{list-style:none;padding:0;{across}:repeat(2,1fr)}}",
            "table": "table{border-collapse:collapse;width:100%}td{padding:9px 12px}td *{margin:0}",
        }[self.layout]
        corner = f"border-radius:{self.round}px"
        rules = (
            f"body{{margin:0;background:{page};color:{text};font:14px/1.45 {font}}}",
            "a{color:inherit;text-decoration:none}nav a{margin-right:16px}",
            f"header{{display:flex;gap:24px;padding:14px 28px;border-bottom:2px solid {accent}}}",
            "main{padding:8px 28px}aside,footer{padding:10px 28px;opacity:.7}",
            "aside a{margin-right:18px}s{opacity:.5;margin:0 6px}",
            flow,
            f"{css('item')}{{background:{card};padding:12px;{corner}}}",
            "main img{width:100%;height:84px;object-fit:cover;"
            f"content:url('data:image/svg+xml,{picture}')}}",
            f"{css('title')}{{font-size:15px;font-weight:700;margin:6px 0}}",
            f"{css('price')}{{color:{accent};font-weight:700}}",
            f"button{{display:block;margin-top:8px;padding:6px 10px;border:0;{corner};"
            f"background:{accent};color:{page}}}",
        )
        return "".join(rules)

    def _field(self, role: str, product: Product) -> str:
        tag = self.tags[role]
        label = f"<span>{self.words[role].replace('-', ' ').title()}</span> " if self.labels else ""
        prop = f' itemprop="{ {"title": "name", "maker": "brand"}.get(role, role) }"'
        text = {
            "title": product.title,
            "maker": product.maker,
            "price": self.amount(product.price),
            "rating": str(product.rating),
            "member": self.amount((product.price * Decimal("0.9")).quantize(Decimal("0.01"))),
            "reviews": f"({product.number % 900 + 3})",
            "sku": f"No. {product.number * 7 % 100_000:05}",
            "stuff": _STUFF[product.number % len(_STUFF)],
        }[role]
        body = escape(text)
        if role == "title" and not self.link_around:
            body = f'<a href="{self.href(product)}">{body}</a>'
        made = label if role != "title" else ""
        made += f"{self._open(tag, role, prop if self.microdata else '')}{body}</{tag}>"
        if role == "price" and self.old_price and product.number % 3 == 0:
            before = f"{self._open('s', 'old')}{self.amount(product.price * 2)}</s>"
            made = before + made if product.number % 2 else made + before
        return made

    def _card(self, product: Product) -> str:
        fields = "".join(self._field(role, product) for role in self.order)
        picture = f'<img src="/i/{product.number}.jpg" alt="{escape(product.title)}">'
        if self.boxed:
            fields = f"{self._open('div', 'box')}{fields}</div>"
        if self.link_around:
            fields = f'<a href="{self.href(product)}">{fields}</a>'
        badge = (
            f"{self._open('i', 'badge')}New</i>" if self.badge and product.number % 4 == 0 else ""
        )
        button = f"{self._open('button', 'button')}Add to cart</button>"
        return f"{picture}{badge}{fields}{button}"

    def _row(self, product: Product) -> str:
        cells = "".join(f"<td>{self._field(role, product)}</td>" for role in self.order)
        if self.link_around:
            cells += f'<td><a href="{self.href(product)}">Details</a></td>'
        cells += f"<td>{self._open('button', 'button')}Add to cart</button></td>"
        return f"{self._open('tr', 'item')}{cells}</tr>"

    def render(self, products: list[Product]) -> str:
        if self.layout == "table":
            body = f"<table>{''.join(map(self._row, products))}</table>"
        else:
            tag = "li" if self.layout == "list" else "article" if self.scheme == "none" else "div"
            cards = [f"{self._open(tag, 'item')}{self._card(p)}</{tag}>" for p in products]
            if self.layout == "rows":
                body = "".join(
                    f'<div class="{self.name("row")}">{"".join(cards[i : i + 5])}</div>'
                    for i in range(0, len(cards), 5)
                )
            elif self.layout == "list":
                body = f"<ul>{''.join(cards)}</ul>"
            else:
                body = f"<section>{''.join(cards)}</section>"
        related = ""
        if self.related:
            links = "".join(
                f'<a href="{self.href(p)}">{escape(p.title)}<b>{self.amount(p.price)}</b></a>'
                for p in products[:4]
            )
            related = f"<aside><h4>Seen recently</h4>{links}</aside>"
        return (
            '<!doctype html><html><head><meta charset="utf-8"><title>Shop</title>'
            f"<style>{self.style()}</style></head><body>"
            '<header><a href="/">Shop</a><nav><a href="/new">New</a><a href="/sale">Sale</a></nav>'
            f"</header><main><h1>Tableware</h1>{body}</main>{related}"
            f"<footer><p>{len(products)} products, free delivery from "
            f"{self.amount(Decimal(50))}</p>"
            "</footer></body></html>"
        )

    def spec(self, name: str) -> Spec:
        """The selectors a person would write for this design."""

        def css(role: str) -> str:
            given = self.name(role)
            return f".{given}" if given else self.tags.get(role, "article")

        item = f"main {css('item')}" if self.name("item") else "main article"
        link = "a" if self.layout != "table" or not self.link_around else "td > a"
        fields = {
            "title": FieldSpec(select=css("title")),
            "maker": FieldSpec(select=css("maker")),
            "price": FieldSpec(select=css("price"), type="number"),
            "rating": FieldSpec(select=css("rating"), type="number"),
            "url": FieldSpec(select=f"{link}@href"),
        }
        return Spec(name=name, item=item, fields=fields)
