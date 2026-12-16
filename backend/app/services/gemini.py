from random import uniform
from time import monotonic, sleep

import httpx

from app.services.personal import provider_key
from app.utils.errors import ServiceError


def generate(model: str, method: str, payload: dict, timeout: float = 45) -> dict:
    key = provider_key()
    if not key:
        raise ServiceError(503, "The server needs a Gemini API key.")
    try:
        deadline = monotonic() + timeout
        for attempt in range(2):
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise ServiceError(504, "Gemini timed out. Try again later.")
            response = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:{method}",
                headers={"x-goog-api-key": key},
                json=payload,
                timeout=httpx.Timeout(remaining, connect=min(5, remaining)),
            )
            if response.status_code != 503:
                break
            # Retry only explicit unavailability, never quota errors or ambiguous timeouts.
            retry_after = response.headers.get("retry-after", "0")
            delay = (
                max(uniform(1, 2), int(retry_after))
                if retry_after.isdecimal() and len(retry_after) < 6
                else timeout
            )
            if attempt or monotonic() + delay + 1 >= deadline:
                raise ServiceError(
                    503, "Gemini is temporarily unavailable. Try again shortly."
                )
            sleep(delay)
        if response.status_code == 429:
            raise ServiceError(429, "Gemini rate limit reached. Try again later.")
        if response.status_code in (400, 401, 403, 404):
            raise ServiceError(
                502,
                "Gemini rejected the request. Check the API key and model settings.",
            )
        response.raise_for_status()
        result = response.json()
        if not isinstance(result, dict):
            raise ValueError
        return result
    except httpx.TimeoutException:
        raise ServiceError(504, "Gemini timed out. Try again later.") from None
    except (ValueError, httpx.HTTPError):
        raise ServiceError(502, "Gemini is unavailable. Try again later.") from None
