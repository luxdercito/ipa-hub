#!/usr/bin/env python3
"""Refresh the IPA list: download iosboom feeds + Kamo direct feeds, dedupe,
verify download URLs, and regenerate source.json (AltStore v2) + web/data.json.

Run: python3 scripts/update.py [--skip-verify]
"""

import json
import hashlib
import os
import re
import sys
import time
import urllib.error
import urllib.request
import concurrent.futures
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

CACHE_DIR = ".url_cache"
HEAD_TIMEOUT = 8  # seconds per HEAD request (reduced from 15)
MAX_WORKERS_DOWNLOAD = 20  # reduced from 100 to avoid rate-limiting
MAX_WORKERS_VERIFY = 32  # reduced from 64 to be gentler on servers
MAX_WORKERS_HEAD = 32  # reduced from 100 for initial HEAD checks

# ---------------------------------------------------------------------------
# Feed definitions: (name, url, kind, required)
#   required=True  → script will WARNING if this feed fails
#   required=False → feed is optional; failure is reported normally
# ---------------------------------------------------------------------------

FEEDS = [
    # required (iosboom default feeds)
    ("ipaomtk", "https://raw.githubusercontent.com/drphe/KhoIPA/main/upload/ipaomtk.json", "dict.apps", True),
    ("buildstore", "https://raw.githubusercontent.com/drphe/KhoIPA/refs/heads/main/upload/repo.buildstore.json", "dict.apps", True),
    ("apptesters", "https://repository.apptesters.org/apps.json", "dict.apps", True),
    ("nabzclan", "https://appstore.nabzclan.vip/repos/scarlet.php", "dict.categories", True),
    # cypwn — big modded-IPA library, all entries carry direct URLs
    ("cypwn", "https://ipa.cypwn.xyz/cypwn.json", "dict.apps", True),
    # external IPA libraries (LiveContainer "Sources") — optional, deduped by bundle id
    ("wuxu", "https://wuxu1.github.io/wuxu-complete-plus.json", "dict.apps", False),
    ("swaggy", "https://raw.githubusercontent.com/swaggyP36000/TrollStore-IPAs/main/apps_esign.json", "dict.apps", False),
    ("quantum", "https://quarksources.github.io/dist/quantumsource.min.json", "dict.apps", False),
    ("quantum2", "https://quarksources.github.io/dist/quantumsource%2B%2B.min.json", "dict.apps", False),
    ("sidestore", "https://community-apps.sidestore.io/sidecommunity.json", "dict.apps", False),
    # optional: Kamo direct-link feeds (flekstore / fastsign / unkeyapp URLs)
    ("lite", "https://raw.githubusercontent.com/drphe/KhoIPA/main/upload/repo.lite.json", "dict.apps", False),
    ("flekstore", "https://raw.githubusercontent.com/drphe/KhoIPA/main/upload/repo.flekstore.json", "dict.apps", False),
    ("unkeyapp", "https://raw.githubusercontent.com/drphe/KhoIPA/main/upload/repo.unkeyapp.json", "dict.apps", False),
    # optional: more large / modded-IPA libraries
    ("wuxu2", "https://wuxu1.github.io/wuxu-complete.json", "dict.apps", False),
    ("dvntm0", "https://raw.githubusercontent.com/dvntm0/AltStore/refs/heads/main/repo.json", "dict.apps", False),
    ("driftywinds", "https://driftywinds.github.io/AltStore/apps.json", "dict.apps", False),
    ("spotc", "https://spotc-repo.yodaluca.dev/AltStore%20Repo.json", "dict.apps", False),
    ("livecont", "https://github.com/LiveContainer/LiveContainer/releases/download/nightly/apps_nightly.json", "dict.apps", False),
    ("stikdebug", "https://stikdebug.xyz/index.json", "dict.apps", False),
    ("utm", "https://alt.getutm.app", "dict.apps", False),
    ("provenance", "https://provenance-emu.com/apps.json", "dict.apps", False),
    # optional: YouProEXTRA / RipeStore / AltStore-Complete + retried mirrors
    ("youproextra", "https://raw.githubusercontent.com/mrdrvt99/Altstore-Repository/main/apps.json", "dict.apps", False),
    ("ripestore", "https://github.com/RipeStore/repos/raw/refs/heads/main/RipeStore.json", "dict.apps", False),
    ("altcomplete", "https://raw.githubusercontent.com/QuarkSources/quarksources.github.io/main/altstore-complete.json", "dict.apps", False),
    # optional: mega-aggregators (each merges dozens of public sources)
    ("accretion", "https://getaccretion.github.io/source.json", "dict.apps", False),
    ("rg_merged", "https://raw.githubusercontent.com/R0GUEEE/sidestore-sources/main/sources/merged.json", "dict.apps", False),
    # optional: official / tool & emulator sources
    ("omni", "https://raw.githubusercontent.com/Omni-Development/The-Omni-Repository/refs/heads/main/app-repo.json", "dict.apps", False),
    ("kb01111", "https://kb01111.github.io/Sideload-Sources/source.json", "dict.apps", False),
    ("burrito", "https://burritosoftware.github.io/altstore/channels/burritosource.json", "dict.apps", False),
    ("ish", "https://ish.app/altstore.json", "dict.apps", False),
    ("oatmeal", "https://altstore.oatmealdome.me", "dict.apps", False),
    ("manic", "https://apps.manicemu.site/altstore", "dict.apps", False),
    ("flycast", "https://github.com/chachillie/Flycast-iOS/raw/refs/heads/main/flycast-ios.json", "dict.apps", False),
    ("odyssey", "https://theodyssey.dev/altstore/odysseysource.json", "dict.apps", False),
    ("geode", "https://ios-repo.geode-sdk.org/altsource/main.json", "dict.apps", False),
    ("crystall1ne", "https://alt.crystall1ne.dev", "dict.apps", False),
    ("retrosekai", "https://repo.untitledcharts.com", "dict.apps", False),
    ("pokemmo", "https://pokemmo.eu/altstore/", "dict.apps", False),
    ("mona", "https://raw.githubusercontent.com/delia-cheminot/mona-hrt/refs/heads/main/ios_source.json", "dict.apps", False),
    # optional (dead today, but retried every run)
    ("zxcvbn", "https://aio.zxcvbn.fyi/r/repo.altstore.json", "dict.apps", False),
    ("swaggy_mirror", "https://swaggy.grr.ovh/repo.json", "dict.apps", False),
    ("ethmods", "https://repo.ethsign.fyi", "dict.apps", False),
    ("foxster", "https://therealfoxster.github.io/altsource-v1/", "dict.apps", False),
    ("ucerts", "https://repo.ucerts.io/apps.json", "dict.apps", False),
    ("minoa", "https://raw.githubusercontent.com/M1noa/Sideload-Tools/main/merged-apps-original-links-no-pal.json", "dict.apps", False),
    ("melonnex", "https://git.ryujinx.app/melonx/emu/-/raw/XC-ios-ht/source.json", "dict.apps", False),
    ("ignited", "https://altstore.ignitedemulator.com/", "dict.apps", False),
    ("yattee", "https://repos.yattee.stream/alt/apps.json", "dict.apps", False),
    ("9ani", "https://9ani.app/api/altstore", "dict.apps", False),
    ("countdown", "https://neoarz.github.io/Countdown-App/Countdown.json", "dict.apps", False),
]

NABZCLAN_CATEGORIES = ["Tweaked", "Utilities", "Games", "Newly Added"]

# ---------------------------------------------------------------------------
# Pinned apps: always shown first in source.json. Edit pinned.json to override
# the names (exact app names from the live set; missing names are skipped).
# Names must match an app name present in the live set, otherwise they are skipped.
# ---------------------------------------------------------------------------

PINNED_DEFAULT = [
    "GTA V Port", "Geometry Dash", "Hill Climb 2", "Standoff 2", "9Kings",
    "InShot", "Car Parking Hack", "Pokemon Cafe Hack", "Royal Match Hack",
    "Candy Crush Saga", "Clash of Clan", "Subway Surfers City", "Trophy Hunter",
    "DUST: Dirt ATV Offroad Racing", "Gridpunk", "Battleheart 2", "Messenger",
    "Superstore Story 3D", "Rising Racer", "Loon - KamoHack", "Township Hack",
]

# Featured groups: shown right after the pinned tops, newest version of each
# app on top. Edit groups.json to override; group order = dict key order.
GROUPS_DEFAULT = {
    "social": ["facebook", "instagram", "tiktok", "messenger", "whatsapp", "snapchat",
               "discord", "telegram", "twitter", "reddit", "threads", "pinterest",
               "signal secure", "weibo", "微博"],
    "music": ["spotify", "soundcloud", "youtube music", "metrolist", "tidal",
              "amazon music"],
}

# ---------------------------------------------------------------------------
# Hack regex: matches common hack/mod indicators in app descriptions.
# Carefully crafted to avoid false positives on legitimate app names/descriptions.
# ---------------------------------------------------------------------------

HACK_RE = re.compile(
    r"\b(crack(?:ed)?|mod(?:d)?|hack(?:ed|s)?|tweak(?:ed|s)?|unlock(?:ed)?|"
    r"disable(?:d)?|no\s*ads?|ad\s*free|adfree|subscription unlocked|free\s+premium|"
    r"vip|god\s+mode|auto\s+win|cheat|infinite|unlimited|lifetime|"
    r"jailbreak|free\s+in-app purchases|bypass)\b",
    re.I,
)

# ---------------------------------------------------------------------------
# Time-to-live for cache entries (seconds). Cached data older than TTL is
# discarded and re-fetched, preventing stale first-bytes hashes from causing
# incorrect deduplication across update runs.
# ---------------------------------------------------------------------------

CACHE_TTL = 86400  # 24 hours


# ---------------------------------------------------------------------------
# Cache helpers with TTL
# ---------------------------------------------------------------------------

def _ensure_cache():
    """Create the cache directory if it does not exist."""
    os.makedirs(CACHE_DIR, exist_ok=True)


def _cache_path(url):
    """Return the disk-cache file path for *url* (SHA-256 hex digest)."""
    if url is None:
        return None
    h = hashlib.sha256(url.encode()).hexdigest()[:16]
    return os.path.join(CACHE_DIR, h + ".json")


def _read_cache(url, max_age=CACHE_TTL):
    """Return cached data for *url* if it exists and is younger than max_age.

    Returns None if the cache file is missing, empty, or older than max_age.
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


# ---------------------------------------------------------------------------
# UA header used for all HTTP requests
# ---------------------------------------------------------------------------

UA = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15"}


# ---------------------------------------------------------------------------
# Feed loading
# ---------------------------------------------------------------------------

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


def fetch_json(url, timeout=60, attempts=4):
    """Fetch and parse JSON from *url* with retries.

    Falls back to ``curl`` if the pure‑Python urllib attempt fails (some
    Cloudflare‑protected hosts require a different TLS fingerprint).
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


# ---------------------------------------------------------------------------
# Delta.bz scraper – retrieves the latest Delta Executor version and direct IPA
# URL.  Returns ``(version, ipa_url)`` or ``(None, None)`` on failure.
# ---------------------------------------------------------------------------

def fetch_delta_bz_info():
    """Scrape delta.bz to obtain the latest version string and a working IPA link.

    Returns a tuple ``(version, ipa_url)``; each element may be ``None`` if
    the corresponding pattern could not be matched.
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


# ---------------------------------------------------------------------------
# Entry point: extract the first http(s) URL from an app dict's known fields.
# ---------------------------------------------------------------------------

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


# ---------------------------------------------------------------------------
# Helper: description verbatim from the source (no re‑phrasing, no truncation)
# ---------------------------------------------------------------------------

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


# ---------------------------------------------------------------------------
# Status emojis: ⚙️ = modified/hacked app, 🟢 = live (URL verified 200)
# ---------------------------------------------------------------------------

def status_emojis(a):
    """Return the emoji string for *a*: ``⚙️`` if hacked, ``🟢`` if live."""
    out = []
    if a.get("hacked"):
        out.append("⚙️")
    if a.get("status") == "live":
        out.append("🟢")
    return "".join(out)


# ---------------------------------------------------------------------------
# Real name + status emojis
# ---------------------------------------------------------------------------

def name_with_flags(a):
    """Return the app name followed by its status emojis (⚙️ / 🟢)."""
    emo = status_emojis(a)
    return f"{a.get('name') or ''} {emo}" if emo else (a.get("name") or "")


# ---------------------------------------------------------------------------
# App normalisation – turn a raw source entry into a canonical dict.
# ---------------------------------------------------------------------------

def normalize(a, src):
    """Convert a raw source entry *a* (from feed *src*) into a canonical dict.

    Fields returned: name, bundleIdentifier, developer, version, size,
    ipa_url, page_url, icon_url, brief, hacked, kamo, src.
    """
    name = (a.get("name") or "").strip()
    # bundleId: prefer the explicit field, otherwise derive from the name
    bid = a.get("bundleIdentifier") or a.get("bundleID") or re.sub(
        r"[^a-z0-9.]", " ", name.lower()).strip()
    blob = " ".join(str(x) for x in [
        name,
        a.get("developerName") or "",
        a.get("localizedDescription") or "",
        a.get("description") or "",
        a.get("category") or "",
    ])
    hacked = bool(HACK_RE.search(blob)) or (src == "nabzclan" and a.get("category") == "Tweaked")
    kamo = "kamo" in blob.lower()
    return {
        "name": name,
        "bundleIdentifier": bid or name.lower().replace(" ", "-"),
        "developer": a.get("developerName") or "",
        "version": a.get("version") or (
            a.get("versions")[0]["version"]
            if a.get("versions") and isinstance(a["versions"][0], dict) else ""
        ) or "",
        "size": a.get("size") or 0,
        "ipa_url": entry_urls(a),
        "page_url": (
            f"https://builds.io/apps/{a.get('bundleIdentifier')}"
            if (src == "buildstore" and a.get("bundleIdentifier"))
            else None
        ),
        "icon_url": a.get("iconURL") or a.get("icon") or "",
        "brief": brief_of(a),
        "hacked": hacked,
        "kamo": kamo,
        "src": src,
    }


# ---------------------------------------------------------------------------
# Group an app into a featured group based on keywords matched in name or
# bundle id.  A keyword prefixed with ``src:`` matches the app's source feed.
# ---------------------------------------------------------------------------

def group_family(a, keywords):
    """Return the first keyword (from *keywords*) that matches *a*.

    ``src:``‑prefixed keywords are matched against the app's source feed name.
    Ordinary keywords are matched (case‑insensitive) against the concatenated
    app name + bundle identifier + developer.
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


# ---------------------------------------------------------------------------
# Ordering: pinned apps → featured groups → remaining apps sorted by
# (bundleIdentifier, name lower‑case, then version descending).
# ---------------------------------------------------------------------------

def order_source(live, pinned_names, groups):
    """Order apps for ``source.json``.

    Order is:
      1. Pinned apps (from *pinned_names*, in the given order).
      2. One app per featured group (newest release per app family, newest on
         top).  A family claimed by an earlier group never repeats in a later
         one.
      3. Everything else, sorted by (bundleIdentifier, name.lower, version
         descending).
    """
    by_name = {}
    for a in live:
        by_name.setdefault((a.get("name") or "").strip().lower(), a)

    pinned, placed_ids, missing = [], set(), []

    # --- pinned apps ---
    for p in pinned_names:
        key = p.strip().lower()
        a = by_name.get(key)
        if a and a["bundleIdentifier"] not in placed_ids:
            pinned.append(a)
            placed_ids.add(a["bundleIdentifier"])
        else:
            missing.append(p)

    # --- featured groups ---
    groups_out = []
    placed_fams = set()
    for gname, keywords in groups.items():
        best = {}
        for a in live:
            if a["bundleIdentifier"] in placed_ids:
                continue
            if group_family(a, keywords) is None:
                continue
            fam = _app_family(a)
            if not fam or fam in placed_fams:
                continue
            prev = best.get(fam)
            if prev is None or _ver_key(a) > _ver_key(prev):
                best[fam] = a
        fams = sorted(best.items(), key=lambda kv: (_ver_key(kv[1]), kv[0]), reverse=True)
        groups_out.extend(app for _, app in fams)
        for fam, app in fams:
            placed_fams.add(fam)
            placed_ids.add(app["bundleIdentifier"])
        print(f"group {gname}: {len(fams)} apps")

    # --- rest of apps ---
    rest = [a for a in live if a["bundleIdentifier"] not in placed_ids]
    rest.sort(key=lambda a: (a["bundleIdentifier"], (a.get("name") or "").lower()))
    rest.sort(key=_ver_key, reverse=True)
    return pinned + groups_out + rest, missing


# ---------------------------------------------------------------------------
# App family = name without numbers (used for grouping).
# ---------------------------------------------------------------------------

def _app_family(a):
    """Return the app family name: strip numeric versions from the app name.

    Example: 'Tiktok 48.2.0 LRD Moe' → 'tiktok lrd moe'.
    """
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


# ---------------------------------------------------------------------------
# Quick deduplication: group by bundleIdentifier then by first-bytes hash.
# Much faster than name‑based dedup because it uses SHA‑256 of the first 256
# bytes of each IPA (no need to download the full file).
# ---------------------------------------------------------------------------

def _quick_dedup(entries):
    """Deduplicate *entries* by bundleIdentifier first, then by first-bytes hash.

    Returns a list with duplicates removed.  Entries that share the same
    bundleIdentifier but have different first‑bytes hashes (different IPA
    content) are kept separate.
    """
    # Phase 1: Group by bundleIdentifier — instant, keeps all variants
    by_bid = {}
    for e in entries:
        bid = e.get("bundleIdentifier") or ""
        by_bid.setdefault(bid, []).append(e)

    # Phase 2: Within each bundleIdentifier group, use first-bytes hash to
    # eliminate exact duplicates (same IPA file under different names).
    deduped = []
    for bid, group in by_bid.items():
        if len(group) == 1:
            deduped.append(group[0])
            continue

        seen_hashes = {}
        for e in group:
            # Check cached hash first; if missing or stale, recompute
            fbh = e.get("_first_bytes_hash")
            if fbh is None or fbh == "":
                # Only recompute if we have a valid ipa_url
                if e.get("ipa_url"):
                    fbh = _first_bytes_hash_cached(e["ipa_url"])
                    e["_first_bytes_hash"] = fbh
                else:
                    # No URL available — keep all entries in this group
                    deduped.extend(group)
                    break

            if fbh is None:
                # No URL available and no cached hash — keep all
                deduped.extend(group)
                break

            if fbh not in seen_hashes:
                seen_hashes[fbh] = e
            # else: exact duplicate by first bytes — skip

        else:
            # Only executed if the inner loop didn't break (all had URLs)
            deduped.extend(seen_hashes.values())

    return deduped


def _first_bytes_hash_cached(url, n=256):
    """Return the SHA‑256 hash of the first *n* bytes fetched from *url*.

    Uses the disk cache (with TTL) so repeated calls for the same URL within
    24 h do not re‑download the data.
    """
    cached = _read_cache(url)
    if cached is not None and cached.get("first_bytes_hash") is not None:
        return cached["first_bytes_hash"]
    try:
        req = urllib.request.Request(url, method="HEAD")
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = resp.read(n)
            h = hashlib.sha256(data).hexdigest()[:16]
        _write_cache(url, {"first_bytes_hash": h, "content_type": resp.headers.get("Content-Type", "")})
        return h
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Main orchestration
# ---------------------------------------------------------------------------

def main():
    """Execute the full IPA‑list refresh cycle."""
    skip_verify = "--skip-verify" in sys.argv

    overall_s = time.time()

    # ---- 1) download feeds in parallel ------------------------------------
    t1 = time.time()
    entries = []
    feed_stats = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS_DOWNLOAD) as executor:
        future_to_src = {
            executor.submit(load_feed, url, kind): src
            for src, url, kind, req in FEEDS
        }
        for future in concurrent.futures.as_completed(future_to_src):
            src = future_to_src[future]
            try:
                apps = future.result()
                feed_stats[src] = len(apps)
                entries.extend(normalize(a, src) for a in apps if isinstance(a, dict))
                print(f"feed {src}: {len(apps)} apps")
            except Exception as e:
                feed_stats[src] = 0
                msg = str(e).splitlines()[0][:120]
                # Distinguish required vs optional in the message
                if any(sr == src for _, _, _, sr in FEEDS if sr):
                    print(f"WARNING: required feed {src} failed: {msg}")
                else:
                    print(f"optional feed {src} unavailable: {msg}")
    t2 = time.time()
    print(f"feeds downloaded in {t2 - t1:.1f}s, {len(entries)} entries")

    # ---- 2) quick dedupe: remove exact duplicates by bundleId + first-bytes hash ----
    t3 = time.time()
    print("quick dedup: grouping by bundleIdentifier + first-bytes hash...")
    entries = _quick_dedup(entries)
    t4 = time.time()
    print(f"quick dedup done in {t4 - t3:.1f}s, {len(entries)} entries after")

    # ---- 3) more nuanced dedupe: same feed-name+bundleid = same app; different
    # names with the same bundle id are distinct variants and must all be kept ----
    t5 = time.time()
    merged = {}
    for e in entries:
        key = (e["bundleIdentifier"], (e["name"] or "").strip().lower())
        m = merged.get(key)
        if m is None:
            m = e
            merged[key] = e
            continue
        # Keep the best ipa_url, size, version, hacked, kamo, developer, icon_url,
        # page_url, brief; concatenate src lists
        if not m["ipa_url"] and e["ipa_url"]:
            m["ipa_url"], m["src"] = e["ipa_url"], e["src"]
        m["size"] = max(m["size"] or 0, e["size"] or 0)
        m["version"] = m["version"] or e["version"]
        m["hacked"] = m["hacked"] or e["hacked"]
        m["kamo"] = m["kamo"] or e["kamo"]
        m["developer"] = m["developer"] or e["developer"]
        m["icon_url"] = m["icon_url"] or e["icon_url"]
        m["brief"] = m.get("brief") or e.get("brief") or ""
        if e["src"] not in m["src"]:
            m["src"] += "+" + e["src"]

    allapps = sorted(merged.values(), key=lambda x: (x["name"] or "").lower())

    # Several versions/variants of the same app keep the ORIGINAL
    # bundleIdentifier (no numeric suffixes): dedupe is by bid+name, so
    # "YouTube" and "YouTubeOLED" that share com.google.ios.youtube are
    # both listed with that same id.
    for a in allapps:
        a["display_bid"] = a["bundleIdentifier"]
    for a in allapps:
        a.setdefault("status", "no_url" if not a["ipa_url"] else "unverified")
    with_url = [a for a in allapps if a["ipa_url"]]
    print(f"total unique: {len(allapps)} | with direct URL: {len(with_url)}")

    # ---- 4) verify URLs in parallel ---------------------------------------
    verified_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if skip_verify:
        for a in with_url:
            a["status"], a["checked_size"] = "unverified", 0
    else:
        def check(a):
            st, size = head_check(a["ipa_url"])
            a["status"] = "live" if st == 200 else ("dead" if st else "unverified")
            a["checked_size"] = size

        print(f"verifying {len(with_url)} URLs (workers={MAX_WORKERS_VERIFY})...")
        t0 = time.time()
        with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS_VERIFY) as ex:
            for i, r in enumerate(ex.map(check, with_url), 1):
                if i % 500 == 0:
                    print(f"  {i}/{len(with_url)}", flush=True)
        print(f"done in {time.time() - t0:.0f}s")

    live = [a for a in with_url if a["status"] == "live"]
    dead = [a for a in with_url if a["status"] == "dead"]
    print(f"live: {len(live)} | dead: {len(dead)} | unverified: {len(with_url) - len(live) - len(dead)}")

    # ---- 5) source.json — AltStore v2, live apps only -----------------------
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    ordered_live, pinned_missing = order_source(live, load_pinned(), load_groups())
    if pinned_missing:
        print("pinned names not found in live set (skipped):", pinned_missing)
    source = {
        "name": "iosboom + Kamo — Verified Downloadable IPAs",
        "identifier": "com.luxder.iosboom-verified",
        "apiVersion": "v2",
        "subtitle": f"IPA Hub — {len(live)} modded iOS apps with verified direct download links",
        "apps": [],
    }

    # Helper to strip markdown links like [text](url) -> text
    def clean_markdown(text):
        if not text:
            return ""
        return re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text).strip()

    # Scrape delta.bz dynamically for Delta Executor version and direct IPA URL
    delta_bz_ver, delta_bz_ipa = fetch_delta_bz_info()

    # Move Delta Executor to position #1 in ordered_live dynamically
    delta_app = None
    other_live = []
    for a in ordered_live:
        bid = a.get("display_bid") or a.get("bundleIdentifier") or ""
        name = (a.get("name") or "").lower()
        if bid == "com.jawad.deltaexrbxstudio" or "delta executor" in name:
            if not delta_app:
                delta_app = a
        else:
            other_live.append(a)

    final_live = ([delta_app] if delta_app else []) + other_live

    for a in final_live:
        a["status"] = "live"  # source.json only carries live apps
        real_name = a["name"] or a["bundleIdentifier"]
        raw_brief = (a.get("brief") or "").strip()
        brief = clean_markdown(raw_brief)
        emo = status_emojis(a)
        name = f"{real_name} {emo}" if emo else real_name
        subtitle = " · ".join([brief] if brief else [])

        is_delta = (a.get("display_bid") == "com.jawad.deltaexrbxstudio" or
                    "delta executor" in (a.get("name") or "").lower())

        # Base version from the app entry
        app_ver = a["version"] or "1.0"
        app_ipa = a["ipa_url"]

        # If this is Delta Executor, try to override version/IPA from delta.bz
        if is_delta:
            if delta_bz_ver:
                app_ver = delta_bz_ver
            if delta_bz_ipa:
                app_ipa = delta_bz_ipa
            subtitle = f"Official delta.bz · v{app_ver}"
            brief = f"Official Delta Executor from delta.bz (v{app_ver})"

        # Icon: for Delta, use the official icon from AppTesters_Repo
        icon_url = a.get("icon_url") or ""
        if is_delta and (not icon_url or "delta.bz" in icon_url):
            icon_url = "https://raw.githubusercontent.com/apptesters-org/AppTesters_Repo/main/icons/com.jawad.deltaexrbxstudio.png"

        source["apps"].append({
            "name": name,
            "subtitle": subtitle or ("Kamo Hacks · live" if a["kamo"] else "live · verified"),
            "iconURL": icon_url,
            "bundleIdentifier": a["display_bid"],
            "type": 2,
            "versions": [{
                "version": app_ver,
                "date": today,
                "size": a["checked_size"] or a["size"] or 0,
                "localizedDescription": brief,
                "downloadURL": app_ipa,
            }],
        })

    with open("source.json", "w") as f:
        json.dump(source, f, indent=1, ensure_ascii=False)

    # ---- 6) web/data.json — everything with a URL, status included ------------
    live_ids = {a["display_bid"] for a in live}
    nonlive = [a for a in allapps if a["display_bid"] not in live_ids
               and (a.get("ipa_url") or a.get("page_url"))]
    data_apps = ordered_live + nonlive
    data = {
        "updated_at": verified_at,
        "stats": {
            "feeds": feed_stats,
            "total_unique": len(allapps),
            "with_url": len(with_url),
            "live": len(live),
            "dead": len(dead),
            "hacked": sum(1 for a in allapps if a["hacked"]),
            "kamo": sum(1 for a in allapps if a["kamo"]),
        },
        "apps": [
            {
                **{k: a[k] for k in (
                    "name", "bundleIdentifier", "developer", "version", "size",
                    "ipa_url", "page_url", "icon_url", "status", "hacked", "kamo", "src")},
                "display_name": name_with_flags(a),
                "display_bid": a.get("display_bid") or a["bundleIdentifier"],
                "brief": a.get("brief") or ""
            }
            for a in data_apps
        ],
    }
    with open("data.json", "w") as f:
        json.dump(data, f, separators=(",", ":"), ensure_ascii=False)

    print(f"wrote source.json ({len(live)} apps) and data.json ({len(data['apps'])} apps)")
    print(json.dumps(data["stats"], indent=1))

# ---- Save run log ----
log_path = "run_log.txt"
log_entries = [
    f"IPA Hub Update Run Log",
    f"======================",
    f"Timestamp: {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
    f"",
    f"Performance Timing:",
    f"  Feeds downloaded: {t2 - t1:.1f}s",
    f"  Quick dedup: {t4 - t3:.1f}s",
    f"  Nuanced dedup: {t5 - t4:.1f}s (approx)",
    f"  URL verification: {time.time() - t0:.0f}s",
    f"",
    f"Results:",
    f"  Total unique apps: {len(allapps)}",
    f"  With direct URL: {len(with_url)}",
    f"  Live: {len(live)}",
    f"  Dead: {len(dead)}",
    f"  Unverified: {len(with_url) - len(live) - len(dead)}",
    f"  Hacked: {sum(1 for a in allapps if a['hacked'])}",
    f"  Kamo: {sum(1 for a in allapps if a['kamo'])}",
    f"",
    f"Feeds stats: {json.dumps(data['stats']['feeds'], indent=2)}",
    f"",
    f"Git commit: {'yes' if not skip_verify else 'no (--skip-verify used)'}",
]
with open(log_path, 'a') as f:
    f.write('\n'.join(log_entries) + '\n')



# ---------------------------------------------------------------------------
# Pinned apps loader
# ---------------------------------------------------------------------------

def load_pinned():
    """Return the list of pinned app names.

    Reads ``pinned.json`` if it exists and is a valid list of strings;
    otherwise returns ``PINNED_DEFAULT``.
    """
    try:
        with open("pinned.json") as f:
            names = json.load(f)
            if isinstance(names, list) and all(isinstance(x, str) for x in names):
                return names
        print("pinned.json is not a list of names; using defaults")
    except FileNotFoundError:
        return PINNED_DEFAULT
    except Exception as e:
        print(f"pinned.json invalid ({e}); using defaults")
    return PINNED_DEFAULT


# ---------------------------------------------------------------------------
# Groups loader
# ---------------------------------------------------------------------------

def load_groups():
    """Return the dict of featured groups.

    Reads ``groups.json`` if it exists and is a valid dict of keyword lists;
    otherwise returns ``GROUPS_DEFAULT``.
    """
    try:
        with open("groups.json") as f:
            data = json.load(f)
        ok = (isinstance(data, dict)
              and all(isinstance(v, list) and all(isinstance(k, str) for k in v)
                      for v in data.values())
              if data else False)
        if ok:
            return data
        print("groups.json is not a dict of keyword lists; using defaults")
    except FileNotFoundError:
        return GROUPS_DEFAULT
    except Exception as e:
        print(f"groups.json invalid ({e}); using defaults")
    return GROUPS_DEFAULT


# ---------------------------------------------------------------------------
# HEAD check for a single URL (used during URL verification)
# ---------------------------------------------------------------------------

def head_check(url, timeout=HEAD_TIMEOUT, retries=1):
    """Perform a HEAD request to *url* and return ``(status_code, size)``.

    The result is cached on disk (with TTL) so repeated checks for the same
    URL within 24 h hit the cache instead of re‑downloading the headers.
    """
    # First check cache
    cached = _read_cache(url, max_age=CACHE_TTL)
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
                _write_cache(url, {"status": code, "size": size,
                                   "content_type": r.headers.get("Content-Type", "")})
                return code, size
        except urllib.error.HTTPError as e:
            # Cache even the 404/500 so we don't re-request
            _write_cache(url, {"status": e.code, "size": 0,
                               "content_type": ""})
            return e.code, 0
        except Exception:
            if attempt < retries - 1:
                time.sleep(1 * (attempt + 1))
    # No success after retries — cache the failure
    _write_cache(url, {"status": 0, "size": 0, "content_type": ""})
    return 0, 0


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    main()
