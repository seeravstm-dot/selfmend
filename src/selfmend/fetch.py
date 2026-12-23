"""Download pages politely."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Sequence

import httpx
import structlog

from selfmend.errors import SelfmendError
from selfmend.settings import Settings

log = structlog.get_logger()
_RETRY = {408, 429, 500, 502, 503, 504}
_ATTEMPTS = 4
_LONGEST_WAIT = 60.0


def expand(url: str) -> list[str]:
    """`/page/{1..3}` stands for three addresses."""
    found = re.search(r"\{(\d+)\.\.(\d+)\}", url)
    if not found:
        return [url]
    first, last = int(found[1]), int(found[2])
    return [
        whole
        for number in range(first, last + 1)
        for whole in expand(url[: found.start()] + str(number) + url[found.end() :])
    ]


def _charset(content: bytes) -> str:
    """The encoding the page itself declares."""
    found = re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", content[:4096], re.I)
    return found[1].decode("ascii") if found else "utf-8"


def _wait(response: httpx.Response | None, attempt: int) -> float:
    asked = response.headers.get("retry-after", "") if response is not None else ""
    seconds = float(asked) if asked.isdecimal() else 2.0**attempt
    return min(seconds, _LONGEST_WAIT)


class _Pace:
    """At least `delay` seconds between two starts."""

    def __init__(self, delay: float) -> None:
        self.delay = delay
        self.next = 0.0

    async def turn(self) -> None:
        now = asyncio.get_running_loop().time()
        start = max(now, self.next)
        self.next = start + self.delay
        await asyncio.sleep(start - now)


async def _one(client: httpx.AsyncClient, url: str, pace: _Pace, slots: asyncio.Semaphore) -> str:
    async with slots:
        for attempt in range(_ATTEMPTS):
            await pace.turn()
            response: httpx.Response | None = None
            try:
                response = await client.get(url)
                if response.status_code not in _RETRY:
                    response.raise_for_status()
                    return response.text
                problem = f"HTTP {response.status_code}"
            except httpx.HTTPStatusError as error:
                raise SelfmendError(f"{url}: HTTP {error.response.status_code}") from error
            except httpx.TransportError as error:
                problem = type(error).__name__
            except httpx.InvalidURL as error:
                raise SelfmendError(f"{url}: {error}") from error
            if attempt + 1 < _ATTEMPTS:
                seconds = _wait(response, attempt)
                log.info("trying again", url=url, problem=problem, seconds=seconds)
                await asyncio.sleep(seconds)
        raise SelfmendError(f"{url}: {problem} after {_ATTEMPTS} attempts")


async def fetch(
    urls: Sequence[str],
    settings: Settings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[tuple[str, str]]:
    """(html, address) of every page, in the given order."""
    pace, slots = _Pace(settings.delay), asyncio.Semaphore(settings.concurrency)
    async with httpx.AsyncClient(
        headers={"user-agent": settings.user_agent},
        timeout=settings.timeout,
        follow_redirects=True,
        default_encoding=_charset,
        transport=transport,
    ) as client:
        try:
            async with asyncio.TaskGroup() as group:
                tasks = [group.create_task(_one(client, url, pace, slots)) for url in urls]
        except* SelfmendError as errors:
            first = errors.exceptions[0]
            raise SelfmendError(str(first)) from first
    return [(task.result(), url) for task, url in zip(tasks, urls, strict=True)]
