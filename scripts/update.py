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

CACHE_DIR = ".url_cache"
HEAD_TIMEOUT = 8  # seconds per HEAD request (reduced from 15)
MAX_WORKERS = 100


def _ensure_cache():
    os.makedirs(CACHE_DIR, exist_ok=True)


def _cache_path(url):
    if url is None:
        return None
    h = hashlib.sha256(url.encode()).hexdigest()[:16]
    return os.path.join(CACHE_DIR, h + ".json")


def _read_cache(url):
    _ensure_cache()
    if url is None:
        return None
    p = _cache_path(url)
    try:
        with open(p, "r") as f:
            return json.load(f)
    except Exception:
        return None


def _write_cache(url, data):
    _ensure_cache()
    p = _cache_path(url)
    with open(p, "w") as f:
        json.dump(data, f)


def _head_bytes_quick(url, n=256):
    """Quick HEAD request: return first N bytes hash hex, or None on failure.
    Uses disk cache to avoid re-requesting same URL."""
    cached = _read_cache(url)
    if cached is not None:
        return cached.get("first_bytes_hash")
    try:
        req = urllib.request.Request(url, method="HEAD")
        with urllib.request.urlopen(req, timeout=HEAD_TIMEOUT) as resp:
            data = resp.read(n)
            h = hashlib.sha256(data).hexdigest()[:16]
        _write_cache(url, {"first_bytes_hash": h, "content_type": resp.headers.get("Content-Type", "")})
        return h
    except Exception:
        return None

UA = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15"}

# (name, url, kind) — kind "dict.apps" or "dict.categories"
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

# Pinned apps: always shown first in source.json. Edit pinned.json to override
# the names (exact app names from the live set; missing names are skipped).
# Names must match an app name present in the live set, otherwise they are skipped.
PINNED_DEFAULT = [
    "GTA V Port", "Geometry Dash", "Hill Climb 2", "Standoff 2", "9Kings",
    "InShot", "Car Parking Hack", "Pokemon Cafe Hack", "Royal Match Hack",
    "Candy Crush Saga", "Clash of Clan", "Subway Surfers City", "Trophy Hunter",
    "DUST: Dirt ATV Offroad Racing", "Gridpunk", "Battleheart 2", "Messenger",
    "Superstore Story 3D", "Rising Racer", "Loon - KamoHack", "Township Hack",
]


def load_pinned():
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


# Featured groups: shown right after the pinned tops, newest version of each
# app on top. Edit groups.json to override; group order = dict key order.
GROUPS_DEFAULT = {
    "social": ["facebook", "instagram", "tiktok", "messenger", "whatsapp", "snapchat",
               "discord", "telegram", "twitter", "reddit", "threads", "pinterest",
               "signal secure", "weibo", "微博"],
    "music": ["spotify", "soundcloud", "youtube music", "metrolist", "tidal",
              "deezer", "amazon music"],
}


def load_groups():
    try:
        with open("groups.json") as f:
            data = json.load(f)
        ok = (isinstance(data, dict)
              and all(isinstance(v, list) and all(isinstance(k, str) for k in v)
                      for v in data.values()))
        if ok:
            return data
        print("groups.json is not a dict of keyword lists; using defaults")
    except FileNotFoundError:
        return GROUPS_DEFAULT
    except Exception as e:
        print(f"groups.json invalid ({e}); using defaults")
    return GROUPS_DEFAULT


def _ver_parts(v):
    m = re.search(r"(\d+(?:\.\d+)*)", str(v or ""))
    parts = [int(x) for x in m.group(1).split(".")] if m else [0]
    while len(parts) < 4:
        parts.append(0)
    return tuple(parts[:4])


def _ver_key(a):
    return _ver_parts(a.get("version"))


def _app_family(a):
    """App family = name without numbers: 'Tiktok 48.2.0 LRD Moe' -> 'tiktok lrd moe'.
    Lets us show only the newest release of each app inside a featured group."""
    nm = (a.get("name") or "").lower()
    nm = re.sub(r"\d+(?:\.\d+)*", "", nm)
    nm = re.sub(r"\b\d+\b", "", nm)
    return re.sub(r"\s+", " ", nm).strip()


def group_family(a, keywords):
    """Group keyword this app belongs to (matched in name or bundle id).
    A keyword prefixed with "src:" matches the app's source feeds instead
    (e.g. "src:wuxu" = apps that come from the wuxu feed)."""
    blob = f"{a.get('name') or ''} {a.get('bundleIdentifier') or ''}".lower()
    for kw in keywords:
        kw = str(kw).lower()
        if kw.startswith("src:"):
            if kw[4:] in (a.get("src") or ""):
                return kw
        elif kw in blob:
            return kw
    return None


def order_source(live, pinned_names, groups):
    """Order: pinned tops, then featured groups (newest release per app family,
    newest on top), then everything else by version desc -> bundleId -> name."""
    by_name = {}
    for a in live:
        by_name.setdefault((a.get("name") or "").strip().lower(), a)
    pinned, placed_ids, missing = [], set(), []
    for p in pinned_names:
        key = p.strip().lower()
        a = by_name.get(key)
        if a and a["bundleIdentifier"] not in placed_ids:
            pinned.append(a)
            placed_ids.add(a["bundleIdentifier"])
        else:
            missing.append(p)

    groups_out = []
    placed_fams = set()
    for gname, keywords in groups.items():
        # newest release wins within each app family; one entry per family.
        # A family claimed by an earlier group never repeats in a later one.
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

    rest = [a for a in live if a["bundleIdentifier"] not in placed_ids]
    rest.sort(key=lambda a: (a["bundleIdentifier"], (a.get("name") or "").lower()))
    rest.sort(key=_ver_key, reverse=True)
    return pinned + groups_out + rest, missing


HACK_RE = re.compile(
    r"\b(crack(?:ed)?|modded?|mod menu|hack(?:ed|s)?|tweak(?:ed|s)?|unlock(?:ed)?|"
    r"disable(?:d)?|no ?ads?|adblock|ad ?free|adfree|subscription unlocked|free premium|vip|"
    r"god ?mode|auto ?win|cheat|infinite|unlimited|lifetime|jailbreak|"
    r"free i?n-?app purchases|bypass)\b",
    re.I,
)


def fetch_json(url, timeout=60, attempts=4):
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
        out = subprocess.check_output(["curl", "-sL", "--max-time", str(timeout), "-A", UA["User-Agent"], url])
        return json.loads(out)
    except Exception as e:
        raise RuntimeError(f"{url}: urllib -> {last}; curl -> {e}")


def fetch_delta_bz_info():
    """Scrape delta.bz to obtain the latest version string and a working direct IPA link."""
    # Try fetching delta.bz directly via curl to parse version and IPA link
    try:
        import subprocess
        out = subprocess.check_output(
            ["curl", "-sL", "--max-time", "15", "-A", UA["User-Agent"], "https://delta.bz/"],
            text=True, errors="replace"
        )
        # Match IPA link from window.open() in JavaScript: window.open('https://...ipa')
        ipa_m = re.search(r"window\.open\('([^']+\.ipa)'\)", out)
        # Fallback: search for any .ipa URL in href attributes
        if not ipa_m:
            ipa_m = re.search(r'href=["\'](https?://[^"\']+\.ipa(?:\?[^"\']*)?)["\']', out, re.I)
        # Match version string: "Version 2.750.2046" or "2.750.2046"
        ver_m = re.search(r'Version\s*[:]?\s*([^\s<]+)', out, re.I)
        if not ver_m:
            ver_m = re.search(r'\b(?:v|version)?\s*(2\.\d{3}(?:\.\d+)*)\b', out, re.I)
        
        ipa_url = ipa_m.group(1) if ipa_m else None
        version = ver_m.group(1).strip() if ver_m else None
        return version, ipa_url
    except Exception as e:
        print(f"delta.bz scraper warning: {e}")
        return None, None


def load_feed(url, kind, timeout=60):
    data = fetch_json(url, timeout)
    if kind == "dict.categories":
        apps = []
        for cat in NABZCLAN_CATEGORIES:
            for a in data.get(cat, []):
                a.setdefault("category", cat)
                apps.append(a)
        return apps
    return data.get("apps", data) if isinstance(data, dict) else data


def fetch_all_heads(urls):
    _ensure_cache()
    results = {}

    def _fetch_one(url):
        return url, _head_bytes_quick(url)

    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {executor.submit(_fetch_one, url): url for url in urls if url}
        for future in concurrent.futures.as_completed(futures):
            url, h = future.result()
            if h is not None:
                results[url] = h

    return results


def entry_urls(a):
    cands = [a.get("downloadURL") or a.get("down") or ""]
    cands += [v.get("downloadURL") or "" for v in (a.get("versions") or []) if isinstance(v, dict)]
    for c in cands:
        if isinstance(c, str) and c.startswith("http"):
            return c
    return None


def brief_of(a):
    """Description kept VERBATIM as it comes from the source page.
    No rephrasing, no truncation, no markdown stripping."""
    return (a.get("localizedDescription") or a.get("description") or a.get("subtitle") or "").strip()



def status_emojis(a):
    """Status emojis: ⚙️ = modified/hacked app, 🟢 = live (URL verified 200)."""
    out = []
    if a.get("hacked"):
        out.append("⚙️")
    if a.get("status") == "live":
        out.append("🟢")
    return "".join(out)


def name_with_flags(a):
    """Real name + status emojis (⚙️ hackeada, 🟢 live)."""
    emo = status_emojis(a)
    return f"{a.get('name') or ''} {emo}" if emo else (a.get("name") or "")


def normalize(a, src):
    name = (a.get("name") or "").strip()
    bid = a.get("bundleIdentifier") or a.get("bundleID") or re.sub(r"[^a-z0-9.]", " ", name.lower()).strip()
    blob = " ".join(str(x) for x in [name, a.get("developerName") or "", a.get("localizedDescription") or "", a.get("description") or "", a.get("category") or ""])
    hacked = bool(HACK_RE.search(blob)) or (src == "nabzclan" and a.get("category") == "Tweaked")
    kamo = "kamo" in blob
    return {
        "name": name,
        "bundleIdentifier": bid or name.lower().replace(" ", "-"),
        "developer": a.get("developerName") or "",
        "version": a.get("version") or (a.get("versions")[0]["version"] if a.get("versions") and isinstance(a["versions"][0], dict) else "") or "",
        "size": a.get("size") or 0,
        "ipa_url": entry_urls(a),
        "page_url": f"https://builds.io/apps/{a.get('bundleIdentifier')}" if (src == "buildstore" and a.get("bundleIdentifier")) else None,
        "icon_url": a.get("iconURL") or a.get("icon") or "",
        "brief": brief_of(a),
        "hacked": hacked,
        "kamo": kamo,
        "src": src,
    }


def head_check(url, timeout=HEAD_TIMEOUT, retries=1):
    # First check cache - if we already verified this URL, reuse the result
    cached = _read_cache(url)
    if cached is not None:
        # Cache has: first_bytes_hash, content_type, and we'll add status/size
        if cached.get("status") is not None:
            return cached["status"], cached.get("size", 0)
    # No cache hit - do HEAD request with shorter timeout
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, method="HEAD", headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                code = r.status
                size = int(r.headers.get("Content-Length") or 0)
                # Cache the result for future runs
                _write_cache(url, {"status": code, "size": size, "content_type": r.headers.get("Content-Type", "")})
                return code, size
        except urllib.error.HTTPError as e:
            # Cache even the 404/500 so we don't re-request
            _write_cache(url, {"status": e.code, "size": 0, "content_type": ""})
            return e.code, 0
        except Exception:
            if attempt < retries - 1:
                time.sleep(1 * (attempt + 1))
    # No success after retries - cache the failure
    _write_cache(url, {"status": 0, "size": 0, "content_type": ""})
    return 0, 0


def _first_bytes_hash(url, n=256):
    """Calculate a quick hash of the first N bytes of a URL response.
    Returns hex string or None if cannot read.
    Uses disk cache to avoid re-requesting same URL."""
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

def _quick_dedup(entries):
    """Deduplicate entries by bundleIdentifier first, then by first-bytes hash.
    Much faster than downloading/verifying all apps.
    """
    # Phase 1: Group by bundleIdentifier — instant, keeps all variants
    by_bid = {}
    for e in entries:
        bid = e.get("bundleIdentifier") or ""
        by_bid.setdefault(bid, []).append(e)

    # Phase 2: Within each bundleIdentifier group, try first-bytes hash
    # to eliminate exact duplicates (same IPA file under different names)
    deduped = []
    for bid, group in by_bid.items():
        if len(group) == 1:
            deduped.append(group[0])
            continue

        seen_hashes = {}
        for e in group:
            fbh = e.get("_first_bytes_hash")  # already computed?
            if fbh is None and e.get("ipa_url"):
                fbh = _first_bytes_hash(e["ipa_url"], 256)
                e["_first_bytes_hash"] = fbh

            if fbh is None:
                # No URL available — keep all
                deduped.extend(group)
                break

            if fbh not in seen_hashes:
                seen_hashes[fbh] = e
            # else: exact duplicate by first bytes — skip

        else:
            # Only executed if the loop didn't break (all had URLs)
            deduped.extend(seen_hashes.values())

    return deduped

def main():
    skip_verify = "--skip-verify" in sys.argv

    # 1) download feeds in parallel
    entries = []
    feed_stats = {}
    # Use ThreadPoolExecutor for parallel feed downloads
    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as executor:
        future_to_src = {
            executor.submit(load_feed, url, kind): src
            for src, url, kind, required in FEEDS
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
                if required:
                    print(f"WARNING: required feed {src} failed: {msg}")
                else:
                    print(f"optional feed {src} unavailable: {msg}")

    # 2) quick dedupe: remove exact duplicates by bundleIdentifier + first-bytes hash
    # This is much faster than the name-based dedup below because it uses
    # SHA-256 of the first 256 bytes of each IPA (no need to download full file).
    print("quick dedup: grouping by bundleIdentifier + first-bytes hash...")
    t0 = time.time()
    entries = _quick_dedup(entries)
    print(f"quick dedup done in {time.time() - t0:.1f}s, {len(entries)} entries after")

    # 3) more nuanced dedupe: same feed-name+bundleid = same app; different names
    # with the same bundle id are distinct variants and must all be kept — names
    # are preserved verbatim.
    merged = {}
    for e in entries:
        key = (e["bundleIdentifier"], (e["name"] or "").strip().lower())
        m = merged.get(key)
        if m is None:
            m = e
            merged[key] = e
            continue
        if not m["ipa_url"] and e["ipa_url"]:
            m["ipa_url"], m["src"] = e["ipa_url"], e["src"]
        m["size"] = max(m["size"] or 0, e["size"] or 0)
        m["version"] = m["version"] or e["version"]
        m["hacked"] = m["hacked"] or e["hacked"]
        m["kamo"] = m["kamo"] or e["kamo"]
        m["developer"] = m["developer"] or e["developer"]
        m["icon_url"] = m["icon_url"] or e["icon_url"]
        m["page_url"] = m["page_url"] or e["page_url"]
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
        a.setdefault("checked_size", 0)
    with_url = [a for a in allapps if a["ipa_url"]]
    print(f"total unique: {len(allapps)} | with direct URL: {len(with_url)}")

    # 3) verify URLs in parallel
    verified_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if skip_verify:
        for a in with_url:
            a["status"], a["checked_size"] = "unverified", 0
    else:
        def check(a):
            st, size = head_check(a["ipa_url"])
            a["status"] = "live" if st == 200 else ("dead" if st else "unverified")
            a["checked_size"] = size
        print(f"verifying {len(with_url)} URLs (64 workers)...")
        t0 = time.time()
        with concurrent.futures.ThreadPoolExecutor(max_workers=64) as ex:
            for i, r in enumerate(ex.map(check, with_url), 1):
                if i % 500 == 0:
                    print(f"  {i}/{len(with_url)}", flush=True)
        print(f"done in {time.time() - t0:.0f}s")

    live = [a for a in with_url if a["status"] == "live"]
    dead = [a for a in with_url if a["status"] == "dead"]
    print(f"live: {len(live)} | dead: {len(dead)} | unverified: {len(with_url) - len(live) - len(dead)}")

    # 4) source.json — AltStore v2, live apps only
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

    # Try scraping delta.bz dynamically for Delta Executor version and direct IPA URL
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
        
        is_delta = (a.get("display_bid") == "com.jawad.deltaexrbxstudio" or "delta executor" in (a.get("name") or "").lower())
        
        # Ensure Delta gets dynamic version from delta.bz if available, clean icon, and working download URL
        app_ver = a["version"] or "1.0"
        app_ipa = a["ipa_url"]
        
        if is_delta:
            if delta_bz_ver:
                app_ver = delta_bz_ver
            if delta_bz_ipa:
                app_ipa = delta_bz_ipa
            subtitle = f"Official delta.bz · v{app_ver}"
            brief = f"Official Delta Executor from delta.bz (v{app_ver})"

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

    # 5) web/data.json — everything with a URL, status included.
    # Live apps come first in the same order as source.json; the rest after.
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
                **{k: a[k] for k in ("name", "bundleIdentifier", "developer", "version", "size",
                                     "ipa_url", "page_url", "icon_url", "status", "hacked", "kamo", "src")},
                "display_name": name_with_flags(a),
                "display_bid": a.get("display_bid") or a["bundleIdentifier"],
                "brief": a.get("brief") or ""}
            for a in data_apps
        ],
    }
    with open("data.json", "w") as f:
        json.dump(data, f, separators=(",", ":"), ensure_ascii=False)

    print(f"wrote source.json ({len(live)} apps) and data.json ({len(data['apps'])} apps)")
    print(json.dumps(data["stats"], indent=1))


if __name__ == "__main__":
    main()
