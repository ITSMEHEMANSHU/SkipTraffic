from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)


async def request_with_retry(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    max_retries: int = 2,
    backoff_seconds: float = 0.5,
    retry_statuses: tuple[int, ...] = (429, 502, 503, 504),
    **kwargs: Any,
) -> httpx.Response:
    """Execute an HTTP request with bounded exponential backoff retries."""
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            response = await client.request(method, url, **kwargs)
            if response.status_code in retry_statuses and attempt < max_retries:
                delay = backoff_seconds * (2**attempt)
                logger.warning(
                    "Transient HTTP %s from %s; retrying in %.2fs (attempt %d/%d)",
                    response.status_code,
                    url,
                    delay,
                    attempt + 1,
                    max_retries,
                )
                await asyncio.sleep(delay)
                continue
            return response
        except (httpx.TimeoutException, httpx.ConnectError, httpx.ReadError) as exc:
            last_exc = exc
            if attempt < max_retries:
                delay = backoff_seconds * (2**attempt)
                logger.warning(
                    "Network error calling %s (%s); retrying in %.2fs (attempt %d/%d)",
                    url,
                    type(exc).__name__,
                    delay,
                    attempt + 1,
                    max_retries,
                )
                await asyncio.sleep(delay)
                continue
            raise
    if last_exc is not None:
        raise last_exc
    raise RuntimeError("Unexpected retry loop exit")
