from __future__ import annotations

import httpx
import pytest

from selfmend.errors import SelfmendError
from selfmend.fetch import expand, fetch
from selfmend.settings import Settings

FAST = Settings(delay=0)


def test_ranges_in_addresses_are_expanded() -> None:
    assert expand("/a") == ["/a"]
    assert expand("/{1..3}") == ["/1", "/2", "/3"]
    assert expand("/{1..2}/{8..9}") == ["/1/8", "/1/9", "/2/8", "/2/9"]


async def test_pages_come_back_in_order() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=f"<p>{request.url.path}</p>")

    urls = [f"https://a.example/{i}" for i in range(6)]
    pages = await fetch(urls, FAST, transport=httpx.MockTransport(answer))
    assert pages == [(f"<p>/{i}</p>", url) for i, url in enumerate(urls)]


async def test_a_busy_server_is_asked_again() -> None:
    answers = [httpx.Response(429, headers={"retry-after": "0"}), httpx.Response(200, text="ok")]
    transport = httpx.MockTransport(lambda _: answers.pop(0))
    assert await fetch(["https://a.example/"], FAST, transport=transport) == [
        ("ok", "https://a.example/")
    ]


async def test_a_missing_page_is_not_asked_again() -> None:
    asked = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        return httpx.Response(404)

    with pytest.raises(SelfmendError, match="HTTP 404"):
        await fetch(["https://a.example/"], FAST, transport=httpx.MockTransport(answer))
    assert len(asked) == 1


async def test_the_page_may_declare_its_encoding() -> None:
    body = '<meta charset="windows-1251"><p>\u0446\u0435\u043d\u0430</p>'.encode("cp1251")
    transport = httpx.MockTransport(
        lambda _: httpx.Response(200, content=body, headers={"content-type": "text/html"})
    )
    [(html, _)] = await fetch(["https://a.example/"], FAST, transport=transport)
    assert "\u0446\u0435\u043d\u0430" in html


async def test_requests_are_spaced(monkeypatch: pytest.MonkeyPatch) -> None:
    waits: list[float] = []

    async def sleep(seconds: float) -> None:
        waits.append(round(seconds, 1))

    monkeypatch.setattr("selfmend.fetch.asyncio.sleep", sleep)
    transport = httpx.MockTransport(lambda _: httpx.Response(200, text="ok"))
    urls = [f"https://a.example/{i}" for i in range(3)]
    await fetch(urls, Settings(delay=5), transport=transport)
    assert waits == [0, 5, 10]
