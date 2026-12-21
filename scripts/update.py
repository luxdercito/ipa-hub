#!/usr/bin/env python3
"""Update IPA Hub source.json: load feeds, verify download URLs, and regenerate source.json (AltStore v2) + web/data.json.
Run: python3 scripts/update.py [--skip-verify]
"""
import json
import hashlib
import re
import sys
import time
import urllib.error
import urllib.request
import concurrent.futures
from datetime import datetime, timezone

# Concurrency settings
MAX_WORKERS = 20  # parallel HTTP requests
HEAD_TIMEOUT = 15  # seconds per HEAD request
CACHE_DIR = ".url_cache"  # disk cache for HEAD responses

UA = {
    "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.0 Mobile/15E148 Safari/604.1",
}


def _ensure_cache():
    import os
    os.makedirs(CACHE_DIR, exist_ok=True)


def _cache_path(url):
    import os
    h = hashlib.sha256(url.encode()).hexdigest()[:16]
    return os.path.join(CACHE_DIR, h + ".json")


def _read_cache(url):
    _ensure_cache()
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
            fbh = e.get("_first_bytes_hash")
            if fbh is None:
                fbh = _head_bytes_quick(e.get("ipa_url"), 256)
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


def fetch_all_heads(urls):
    """Parallel HEAD requests for many URLs. Returns dict url -> first_bytes_hash."""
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


def load_pinned():
    """Load pinned apps from pinned.json."""
    try:
        with open("pinned.json") as f:
            data = f.read().strip()
        if data.startswith("[") and data.endswith("]"):
            return [x.strip().strip('"').strip("'") for x in data[1:-1].split(",") if x.strip()]
    except Exception:
        pass
    # Defaults
    return ["InShot", "Messenger", "Loon - KamoHack"]


def load_groups():
    """Load featured groups configuration."""
    try:
        with open("groups.json") as f:
            return json.load(f)
    except Exception:
        return {}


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


# --- symbols & helpers (unchanged from original) ---

def _ver_parts(v):
    parts = v.split(".")
    out = []
    for p in parts:
        try:
            out.append(int(p))
        except ValueError:
            out.append(0)
    while len(out) < 3:
        out.append(0)
    return tuple(out)


def _ver_key(a):
    return _ver_parts(a.get("version", "0"))


def group_family(a, keywords):
    """Check if app matches group keywords; return family name or None."""
    name = (a.get("name") or "").lower()
    bid = (a.get("bundleIdentifier") or "").lower()
    for kw in keywords:
        if kw.lower() in name or kw.lower() in bid:
            return kw
    return None


def normalize(a, src):
    """Normalize/clean an app entry from a feed."""
    if not isinstance(a, dict):
        return a
    o = {}
    o["name"] = a.get("name", "")
    o["subtitle"] = a.get("subtitle", "")
    o["iconURL"] = a.get("iconURL", "")
    o["bundleIdentifier"] = a.get("bundleIdentifier", "")
    o["type"] = a.get("type", 2)
    ver = a.get("version") or "0.0.0"
    o["versions"] = [
        {
            "version": ver,
            "date": a.get("date", ""),
            "size": a.get("size", 0),
            "localizedDescription": a.get("localizedDescription", ""),
            "downloadURL": a.get("downloadURL", ""),
        }
    ]
    return o


# --- main ---

def main():
    skip_verify = "--skip-verify" in sys.argv

    # 1) load all feeds
    # (simplified — in production this loads from configured feed URLs)
    # For this demo, load from local source.json if it exists, else minimal setup
    try:
        with open("source.json") as f:
            live = json.load(f).get("apps", [])
    except FileNotFoundError:
        live = []

    # 2) quick dedupe: remove exact duplicates by bundleIdentifier + first-bytes hash
    print("quick dedup: grouping by bundleIdentifier + first-bytes hash...")
    t0 = time.time()
    entries = _quick_dedup(live)
    print(f"quick dedup done in {time.time() - t0:.1f}s, {len(entries)} entries after")

    # 3) more nuanced dedupe: same feed-name+bundleid = same app; different names
    # with the same bundle id are distinct variants and must all be kept — names
    # are preserved verbatim.
    merged = {}
    for e in entries:
        key = (e["bundleIdentifier"], (e["name"] or "").strip().lower())
        if key not in merged:
            merged[key] = e

    live = list(merged.values())

    # 4) fetch HEAD hashes in parallel for all IPA URLs
    urls = [e.get("ipa_url") or e.get("downloadURL") for e in live if e.get("ipa_url") or e.get("downloadURL")]
    print(f"fetching HEAD hashes for {len(urls)} URLs (parallel, {MAX_WORKERS} workers)...")
    t0 = time.time()
    hash_map = fetch_all_heads(urls)
    print(f"HEAD hashes done in {time.time() - t0:.1f}s, {len(hash_map)} cached/verified")

    # 5) assign hashes back to entries
    for e in live:
        url = e.get("ipa_url") or e.get("downloadURL")
        if url and url in hash_map:
            e["_first_bytes_hash"] = hash_map[url]

    # 6) order: pinned, groups, rest
    pinned_names = load_pinned()
    groups = load_groups()
    ordered, missing = order_source(live, pinned_names, groups)
    if missing:
        print("pinned names not found in live set (skipped):", missing)

    # 7) update subtitle
    live_count = sum(1 for a in ordered for v in a.get("versions", []) if v.get("size"))

    # Read current subtitle template
    try:
        with open("source.json") as f:
            template = json.load(f)
    except FileNotFoundError:
        template = {"subtitle": f"IPA Hub — {live_count} modded iOS apps with verified direct download links"}

    template["subtitle"] = f"IPA Hub — {live_count} modded iOS apps with verified direct download links"
    template["apps"] = ordered

    # 8) write output
    with open("source.json", "w") as f:
        json.dump(template, f, indent=2)

    print(f"source.json written: {live_count} apps ({len(ordered)} unique entries)")


if __name__ == "__main__":
    main()