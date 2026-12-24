#!/usr/bin/env python3
"""HEAD check for URL verification."""

import time
import urllib.error
import urllib.request
from email.utils import parsedate_to_datetime

from .config import HEAD_TIMEOUT, MAX_WORKERS_VERIFY
from .config import UA
from .cache import _read_cache


def _empty():
    """Failure shape shared by all error paths: no cached, no network, 4xx/5xx."""
    return {"status": 0, "size": 0, "content_type": "", "updated": "", "etag": ""}


def _hdr_result(status, size, headers):
    """Build the result dict from a response: size, content-type, the file's
    Last-Modified (as ISO date) and ETag (file fingerprint)."""
    out = {"status": status, "size": size,
           "content_type": headers.get("Content-Type") or "",
           "updated": "", "etag": headers.get("ETag") or "",
           "content_disposition": ""}
    lm = headers.get("Last-Modified")
    if lm:
        try:
            out["updated"] = parsedate_to_datetime(lm).date().isoformat()
        except Exception:
            pass
    return out


def range_check(url, timeout=HEAD_TIMEOUT):
    """Verify a GET-only URL (HEAD unsupported) with a 1-byte Range request.

    Returns the same dict shape as ``head_check``; ``size`` comes from
    ``Content-Range`` when available, 0 otherwise.
    """
    req = urllib.request.Request(url, headers={**UA, "Range": "bytes=0-0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            cr = r.headers.get("Content-Range") or ""
            size = int(cr.split("/")[-1]) if "/" in cr else 0
            return _hdr_result(r.status, size, r.headers)
    except urllib.error.HTTPError as e:
        d = _empty()
        d["status"] = e.code
        return d
    except Exception:
        return _empty()


def head_check(url, timeout=HEAD_TIMEOUT, retries=1):
    """HEAD-check *url* and return ``{status, size, content_type, updated, etag}``.

    The result is cached on disk (with TTL) so repeated checks for the same
    URL within 24 h hit the cache instead of re-requesting headers.
    """
    # First check cache
    from .cache import CACHE_TTL as _CACHE_TTL
    cached = _read_cache(url, max_age=_CACHE_TTL)
    if cached is not None and cached.get("status") is not None:
        return {"status": cached["status"],
                "size": cached.get("size", 0),
                "content_type": cached.get("content_type", ""),
                "updated": cached.get("updated", ""),
                "etag": cached.get("etag", ""),
                "content_disposition": cached.get("content_disposition", "")}

    # No cache hit — do HEAD request
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, method="HEAD", headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                res = _hdr_result(r.status,
                                  int(r.headers.get("Content-Length") or 0),
                                  r.headers)
                res["content_disposition"] = r.headers.get("Content-Disposition") or ""
                # Cache the result for future runs
                from .cache import _write_cache
                _write_cache(url, {k: res[k] for k in
                                   ("status", "size", "content_type", "updated",
                                    "etag", "content_disposition")})
                return res
        except urllib.error.HTTPError as e:
            # Cache only terminal "gone" codes: 4xx like 429 (throttled) must
            # not poison the list for 24 h, and neither must 5xx
            if e.code in (404, 410):
                from .cache import _write_cache
                _write_cache(url, {"status": e.code, "size": 0, "content_type": ""})
            d = _empty()
            d["status"] = e.code
            return d
        except Exception:
            if attempt < retries - 1:
                time.sleep(1 * (attempt + 1))
    # Network failure: NOT cached — a 24 h blip must not keep a live URL out of source.json
    return _empty()
