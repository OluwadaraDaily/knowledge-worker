import logging
import math
import time
from typing import Literal
from urllib.parse import urlparse

import httpx

OpenAIErrorKind = Literal[
    "authentication", "quota", "rate_limit", "transient", "upstream", "malformed"
]

logger = logging.getLogger(__name__)

OPENAI_TIMEOUT_SECONDS = 30.0
OPENAI_MAX_ATTEMPTS = 3
OPENAI_RETRY_BASE_SECONDS = 0.5
OPENAI_MAX_RETRY_DELAY_SECONDS = 5.0
OPENAI_RETRYABLE_STATUS_CODES = frozenset({408, 409, 500, 502, 503, 504})


class OpenAIError(Exception):
    """A safe, classified OpenAI failure that never includes credentials or input text."""

    def __init__(
        self,
        message: str,
        *,
        kind: OpenAIErrorKind = "upstream",
        status_code: int | None = None,
    ) -> None:
        self.kind = kind
        self.status_code = status_code
        super().__init__(message)


def post_json(
    url: str,
    api_key: str,
    payload: dict[str, object],
    transport: httpx.BaseTransport | None = None,
) -> object:
    """POST to OpenAI with bounded retries and return the decoded JSON body."""
    response = _post(url, api_key, payload, transport)
    try:
        body: object = response.json()
    except (TypeError, ValueError) as error:
        raise OpenAIError("OpenAI returned an invalid response", kind="malformed") from error
    return body


def _post(
    url: str,
    api_key: str,
    payload: dict[str, object],
    transport: httpx.BaseTransport | None,
) -> httpx.Response:
    headers = {"Authorization": f"Bearer {api_key}"}
    path = urlparse(url).path
    with httpx.Client(timeout=OPENAI_TIMEOUT_SECONDS, transport=transport) as client:
        for attempt in range(OPENAI_MAX_ATTEMPTS):
            is_last_attempt = attempt == OPENAI_MAX_ATTEMPTS - 1
            started = time.perf_counter()
            try:
                response = client.post(url, json=payload, headers=headers)
            except httpx.RequestError as error:
                logger.warning(
                    "OpenAI POST %s network error %s (attempt %d/%d)",
                    path,
                    type(error).__name__,
                    attempt + 1,
                    OPENAI_MAX_ATTEMPTS,
                )
                if not is_last_attempt:
                    time.sleep(_retry_delay(attempt, None))
                    continue
                raise OpenAIError("OpenAI request failed", kind="transient") from error

            status_code = response.status_code
            elapsed_ms = (time.perf_counter() - started) * 1000
            if status_code < 400:
                logger.info("OpenAI POST %s -> %d in %.0fms", path, status_code, elapsed_ms)
                return response
            logger.warning(
                "OpenAI POST %s -> %d in %.0fms (attempt %d/%d)",
                path,
                status_code,
                elapsed_ms,
                attempt + 1,
                OPENAI_MAX_ATTEMPTS,
            )
            if status_code in {401, 403}:
                raise OpenAIError(
                    "OpenAI rejected the credentials",
                    kind="authentication",
                    status_code=status_code,
                )
            if status_code == 429 and _is_out_of_credit(response):
                # Same status as a rate limit, but waiting never fixes it: don't retry.
                raise OpenAIError(
                    "OpenAI account has no remaining credit", kind="quota", status_code=429
                )
            if status_code == 429 or status_code in OPENAI_RETRYABLE_STATUS_CODES:
                if not is_last_attempt:
                    time.sleep(_retry_delay(attempt, response))
                    continue
                raise OpenAIError(
                    "OpenAI rate limit exceeded" if status_code == 429 else "OpenAI request failed",
                    kind="rate_limit" if status_code == 429 else "transient",
                    status_code=status_code,
                )
            raise OpenAIError("OpenAI request failed", status_code=status_code)

    raise OpenAIError("OpenAI request failed", kind="transient")


def _is_out_of_credit(response: httpx.Response) -> bool:
    """OpenAI's 429 for an exhausted balance or spending limit, as opposed to too many requests."""
    try:
        body: object = response.json()
    except ValueError:
        return False
    error = body.get("error") if isinstance(body, dict) else None
    if not isinstance(error, dict):
        return False
    return "insufficient_quota" in (error.get("code"), error.get("type"))


def _retry_delay(attempt: int, response: httpx.Response | None) -> float:
    if response is not None:
        raw_value = response.headers.get("Retry-After")
        if raw_value is not None:
            try:
                seconds = float(raw_value)
            except ValueError:
                seconds = -1.0
            if math.isfinite(seconds) and seconds >= 0:
                return min(seconds, OPENAI_MAX_RETRY_DELAY_SECONDS)
    delay = OPENAI_RETRY_BASE_SECONDS * (2**attempt)
    return float(min(delay, OPENAI_MAX_RETRY_DELAY_SECONDS))
