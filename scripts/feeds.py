#!/usr/bin/env python3
"""Feed loading and downloading for IPA Hub update script."""

import json
import hashlib
import os
import re
import sys
import time
import urllib.error
import urllib.request
import concurrent.futures
from .config import (
    FEEDS, CACHE_DIR, HEAD_TIMEOUT, MAX_WORKERS_DOWNLOAD,
    MAX_WORKERS_VERIFY, MAX_WORKERS_HEAD, CACHE_TTL
)
from .cache import _read_cache, _write_cache
from .normalize import brief_of, entry_urls
from .groups import group_family, load_groups, GROUPS_DEFAULT
from .order import order_source, load_pinned, PINNED_DEFAULT
from .dedup import _quick_dedup
from .head_check import head_check
from zoneinfo import ZoneInfo

# UA header used for all HTTP requests
UA = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15"}

# NABZCLAN categories
NABZCLAN_CATEGORIES = ["Tweaked", "Utilities", "Games", "Newly Added"]


def fetch_json(url, timeout=60, attempts=4):
    """Fetch and parse JSON from *url* with retries.
    
    Falls back to ``curl`` if the pure‑Python urllib attempt fails.
    """
    last = None
    for i in range(attempts):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)
        except Exception as e:
            last = e
            time.sleep(2 * (i + 1))
    # fallback: curl (different TLS fingerprint, gets past some Cloudflare 520s)
    try:
        import subprocess
        out = subprocess.check_output(
            ["curl", "-sL", "--max-time", str(timeout), "-A", UA["User-Agent"], url]
        )
        return json.loads(out)
    except Exception as e:
        raise RuntimeError(f"{url}: urllib -> {last}; curl -> {e}")


def load_feed(url, kind, timeout=60):
    """Download and parse a feed at *url* with the given *kind*.
    
    Returns a list of app dicts.  For ``dict.categories`` the function also
    wraps each app with its category tag.
    """
    data = fetch_json(url, timeout)
    if kind == "dict.categories":
        apps = []
        for cat in NABZCLAN_CATEGORIES:
            for a in data.get(cat, []):
                a.setdefault("category", cat)
                apps.append(a)
        return apps
    return data.get("apps", data) if isinstance(data, dict) else data


def load_aresign_feed():
    """Fetch the iosboom live catalog (aressign API) and return app dicts.

    Only apps that allow a direct IPA download and carry a bundle id are kept.
    Download URLs point at the aressign download endpoint (GET-only, no HEAD),
    so they are verified later with ``range_check`` instead of ``head_check``.
    """
    from .config import ARESIGN_CATALOG_URL, ARESIGN_DL_PREFIX
    data = fetch_json(ARESIGN_CATALOG_URL, timeout=90, attempts=2)
    apps = data.get("apps", []) if isinstance(data, dict) else data
    out = []
    for a in apps:
        if not (a.get("allowIpaDownload") and a.get("bundleId") and a.get("slug")):
            continue
        out.append({
            "name": a.get("name"),
            "bundleIdentifier": a["bundleId"],
            "developerName": a.get("developer") or "",
            "description": a.get("subtitle") or "",
            "category": a.get("category") or "",
            "version": a.get("version") or "",
            "size": a.get("sizeBytes") or 0,
            "iconURL": a.get("iconUrl") or "",
            "downloadURL": ARESIGN_DL_PREFIX + a["slug"],
        })
    return out


def load_local_extra():
    """Load the local manual-import feed (``extra_feeds.json``) from the repo root.

    Apps added here are stable niches missing from public feeds (jailbreak /
    signing tools, etc.) and are merged into every pipeline run so they stay
    in ``source.json`` across regenerations.  Returns ``[]`` if the file is
    absent so the pipeline keeps working.
    """
    import os
    path = os.path.join(os.getcwd(), "extra_feeds.json")
    if not os.path.exists(path):
        return []
    data = json.load(open(path))
    return data.get("apps", []) if isinstance(data, dict) else data


def fetch_delta_bz_info():
    """Scrape delta.bz to obtain the latest version string and a working IPA link.
    
    Returns a tuple ``(version, ipa_url)`` or ``(None, None)`` on failure.
    """
    try:
        import subprocess
        out = subprocess.check_output(
            ["curl", "-sL", "--max-time", "15", "-A", UA["User-Agent"], "https://delta.bz/"],
            text=True, errors="replace"
        )
        # Match IPA link from window.open() in JavaScript:
        #   window.open('https://...ipa')
        ipa_m = re.search(r"window\.open\('([^']+\.ipa)'\)", out)
        # Fallback: search for any .ipa URL in href attributes
        if not ipa_m:
            ipa_m = re.search(
                r'href=["\'](https?://[^"\']+\.ipa(?:\?[^"\']*)?)["\']',
                out, re.I,
            )
        # Match version string: "Version 2.750.2046" or "2.750.2046"
        ver_m = re.search(r'Version\s*[:]?\s*([^\s<]+)', out, re.I)
        if not ver_m:
            ver_m = re.search(
                r'\b(?:v|version)?\s*(2\.\d{3}(?:\.\d+)*)\b', out, re.I
            )
        
        ipa_url = ipa_m.group(1) if ipa_m else None
        version = ver_m.group(1).strip() if ver_m else None
        return version, ipa_url
    except Exception as e:
        print(f"delta.bz scraper warning: {e}")
        return None, None


def ping(url, timeout=5):
    """Return True if *url* responds to a HEAD request within *timeout* s."""
    try:
        req = urllib.request.Request(url, method="HEAD", headers=UA)
        urllib.request.urlopen(req, timeout=timeout).close()
        return True
    except Exception:
        return False


def head_size(url, timeout=HEAD_TIMEOUT):
    """Return the Content-Length of *url* via a HEAD request, or -1 if unknown."""
    try:
        req = urllib.request.Request(url, method="HEAD", headers=UA)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            v = r.headers.get("Content-Length")
            return int(v) if v else -1
    except Exception:
        return -1


def entry_urls(a):
    """Return the first direct IPA download URL found in *a*."""
    cands = [a.get("downloadURL") or a.get("down") or ""]
    cands += [
        v.get("downloadURL") or ""
        for v in (a.get("versions") or [])
        if isinstance(v, dict)
    ]
    for c in cands:
        if isinstance(c, str) and c.startswith("http"):
            return c
    return None


def brief_of(a):
    """Return the app description verbatim as it comes from the source page."""
    return (
        a.get("localizedDescription")
        or a.get("description")
        or a.get("subtitle")
        or ""
    ).strip()