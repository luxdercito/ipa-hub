#!/usr/bin/env python3
"""App normalisation and helper functions."""

import json
import re
from .config import HACK_RE, NABZCLAN_CATEGORIES
from .config import UA
from .cache import _read_cache, _write_cache, CACHE_TTL


def name_with_flags(a):
    """Return the app name followed by its status emojis (⚙️ / 🟢)."""
    emo = status_emojis(a)
    return f"{a.get('name') or ''} {emo}" if emo else (a.get("name") or "")


def status_emojis(a):
    """Return the emoji string for *a*: ``🟢`` if live, ``⚙️(MOD)`` if modded."""
    out = []
    if a.get("status") == "live":
        out.append("🟢")
    # Always show MOD indicator since hacked flag is removed
    out.append("⚙️(MOD)")
    return "".join(out)


def _app_family(a):
    """Return the app family name: strip numeric versions from the app name."""
    nm = (a.get("name") or "").lower()
    nm = re.sub(r"\d+(?:\.\d+)*", "", nm)
    nm = re.sub(r"\b\d+\b", "", nm)
    return re.sub(r"\s+", " ", nm).strip()


def _ver_parts(v):
    """Parse a version string into a 4‑tuple of integers, padding with zeros."""
    m = re.search(r"(\d+(?:\.\d+)*)", str(v or ""))
    parts = [int(x) for x in m.group(1).split(".")] if m else [0]
    while len(parts) < 4:
        parts.append(0)
    return tuple(parts[:4])


def _ver_key(a):
    """Return a comparison key for *a*['version'] suitable for sorting."""
    return _ver_parts(a.get("version"))


def group_family(a, keywords):
    """Return the first keyword (from *keywords*) that matches *a*.
    
    ``src:``‑prefixed keywords are matched against the app's source feed name.
    Ordinary keywords are matched (case‑insensitive) against the concatenated
    app name + bundle identifier.
    """
    blob = f"{a.get('name') or ''} {a.get('bundleIdentifier') or ''}".lower()
    for kw in keywords:
        kw = str(kw).lower()
        if kw.startswith("src:"):
            if kw[4:] in (a.get("src") or ""):
                return kw
        elif kw in blob:
            return kw
    return None


def brief_of(a):
    """Return the app description verbatim as it comes from the source page.

    Order of preference: ``localizedDescription`` → ``description`` →
    ``subtitle`` → empty string.  Nothing is stripped or re‑written.
    """
    return (
        a.get("localizedDescription")
        or a.get("description")
        or a.get("subtitle")
        or ""
    ).strip()


def entry_urls(a):
    """Return the first direct IPA download URL found in *a*.

    Checks ``downloadURL``, then ``down``, then entries under ``versions``.
    Returns the matching string or ``None``.
    """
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