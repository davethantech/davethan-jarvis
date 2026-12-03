"""Bounded retries for idempotent source reads and event submissions."""
import time

import httpx


def retry_remote(request):
    for attempt in range(3):
        delay = 2**attempt
        try:
            return request()
        except httpx.HTTPStatusError as error:
            if attempt == 2 or error.response.status_code not in {429, 500, 502, 503, 504}:
                raise
            after = error.response.headers.get('Retry-After', '')
            if after.isascii() and after.isdigit() and len(after) <= 6:
                delay = min(10, max(delay, int(after)))
        except httpx.TransportError:
            if attempt == 2:
                raise
        time.sleep(delay)
