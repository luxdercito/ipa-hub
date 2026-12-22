#!/usr/bin/env python3
"""HEAD check for URL verification."""

import time
import urllib.error
import urllib.request
from .config import HEAD_TIMEOUT, MAX_WORKERS_VERIFY
from .config import UA
from .cache import _read_cache


def range_check(url, timeout=HEAD_TIMEOUT):
    """Verify a GET-only URL (HEAD unsupported) with a 1-byte Range request.

    Returns ``(status_code, size)`` like ``head_check``: ``size`` comes from
    ``Content-Range`` when available, 0 otherwise.
    """
    req = urllib.request.Request(url, headers={**UA, "Range": "bytes=0-0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            cr = r.headers.get("Content-Range") or ""
            size = int(cr.split("/")[-1]) if "/" in cr else 0
            return r.status, size
    except urllib.error.HTTPError as e:
        return e.code, 0
    except Exception:
        return 0, 0


def head_check(url, timeout=HEAD_TIMEOUT, retries=1):
    """Perform a HEAD request to *url* and return ``(status_code, size)``.
    
    The result is cached on disk (with TTL) so repeated checks for the same
    URL within 24 h hit the cache instead of re‑downloading the headers.
    """
    # First check cache
    from .cache import CACHE_TTL as _CACHE_TTL
    cached = _read_cache(url, max_age=_CACHE_TTL)
    if cached is not None and cached.get("status") is not None:
        return cached["status"], cached.get("size", 0)

    # No cache hit — do HEAD request
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, method="HEAD", headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                code = r.status
                size = int(r.headers.get("Content-Length") or 0)
                # Cache the result for future runs
                from .cache import _write_cache
                _write_cache(url, {"status": code, "size": size,
                                   "content_type": r.headers.get("Content-Type", "")})
                return code, size
        except urllib.error.HTTPError as e:
            # Cache even the 404/500 so we don't re-request
            from .cache import _write_cache
            _write_cache(url, {"status": e.code, "size": 0,
                               "content_type": ""})
            return e.code, 0
        except Exception:
            if attempt < retries - 1:
                time.sleep(1 * (attempt + 1))
    # No success after retries — cache the failure
    from .cache import _write_cache
    _write_cache(url, {"status": 0, "size": 0, "content_type": ""})
    return 0, 0