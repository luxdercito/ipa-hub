#!/usr/bin/env python3
"""Cache helpers with TTL for IPA Hub update script."""

import json
import os
import time
from .config import CACHE_DIR, CACHE_TTL


def _ensure_cache():
    """Create the cache directory if it does not exist."""
    os.makedirs(CACHE_DIR, exist_ok=True)


def _cache_path(url):
    """Return the disk-cache file path for *url* (SHA-256 hex digest)."""
    if url is None:
        return None
    import hashlib
    h = hashlib.sha256(url.encode()).hexdigest()[:16]
    return os.path.join(CACHE_DIR, h + ".json")


def _read_cache(url, max_age=CACHE_TTL):
    """Return cached data for *url* if it exists and is younger than max_age.

    Returns None if the cache file is missing, empty, or older than max_age.
    Stale entries are auto-removed.
    """
    _ensure_cache()
    if url is None:
        return None
    p = _cache_path(url)
    try:
        mtime = os.path.getmtime(p)
        if time.time() - mtime > max_age:
            # Stale — remove so it gets re-fetched
            try:
                os.remove(p)
            except OSError:
                pass
            return None
        with open(p, "r") as f:
            return json.load(f)
    except Exception:
        return None


def _write_cache(url, data):
    """Write *data* to the disk cache for *url* with modification time."""
    _ensure_cache()
    p = _cache_path(url)
    with open(p, "w") as f:
        json.dump(data, f)