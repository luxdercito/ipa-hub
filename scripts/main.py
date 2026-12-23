#!/usr/bin/env python3
"""Main orchestration for IPA Hub update script.

Executes the full refresh cycle with timing for each step:
- Feeds download (with optional local cache)
- Quick dedup (first-bytes hash)
- Nuanced dedup (bid+name)
- URL verification
- Source.json and data.json generation
"""

import concurrent.futures
import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime, timezone

from .config import (
    FEEDS, MAX_WORKERS_DOWNLOAD, MAX_WORKERS_VERIFY,
    HEAD_TIMEOUT, ARESIGN_DL_PREFIX
)
from .feeds import (
    load_feed, fetch_json, fetch_delta_bz_info, load_aresign_feed,
    load_local_extra,
    entry_urls, brief_of, head_size, ping
)
from .normalize import (
    normalize, name_with_flags, status_emojis, _app_family,
    _ver_parts, _ver_key, group_family
)
from .dedup import _quick_dedup
from .head_check import head_check, range_check
from .telegram import load_telegram_feeds
from .order import order_source, load_pinned, load_groups
from .cache import CACHE_TTL, _read_cache, _write_cache

# --- Global size cache for feeds ---
CACHE_FILE = ".feed_hash_cache.json"
SIZE_FILE = ".feed_size_cache.json"


def _get_feed_hash_cache():
    """Load the global feed hash cache from disk, or return empty dict."""
    try:
        with open(CACHE_FILE, "r") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_feed_hash_cache(cache):
    """Save the global feed hash cache to disk."""
    try:
        with open(CACHE_FILE, "w") as f:
            json.dump(cache, f)
    except Exception:
        pass


def _get_total_feed_size():
    """HEAD all feeds in parallel and sum their Content-Length.

    Returns ``(total_bytes, unknown_count)`` — *unknown_count* is how many
    feeds did not report a size.  A non-zero count means the total is
    unreliable and the pipeline must run anyway.
    """
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS_VERIFY) as ex:
        sizes = list(ex.map(lambda f: head_size(f[1]), FEEDS))
    total = sum(s for s in sizes if s > 0)
    return total, sum(1 for s in sizes if s < 0)


def _load_size_cache():
    try:
        with open(SIZE_FILE, "r") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_size_cache(total):
    try:
        with open(SIZE_FILE, "w") as f:
            json.dump({"total_bytes": total, "updated_at":
                       datetime.now(timezone.utc).isoformat(timespec="seconds")}, f)
    except Exception:
        pass


def _compute_data_hash(data):
    """Compute a SHA-256 hash of *data* (bytes or str), short 16-char hex."""
    if isinstance(data, str):
        data = data.encode()
    return hashlib.sha256(data).hexdigest()[:16]


def main():
    """Execute the full IPA‑list refresh cycle with step timing."""
    skip_verify = "--skip-verify" in sys.argv

    # ---- Initialize step timers ----
    step_s = {
        "overall_start": time.time(),
        "feeds_download": None,
        "quick_dedup": None,
        "nuanced_dedup": None,
        "url_verification": None,
        "overall_end": None,
    }

    # ===================================================================
    # Step 1: Download feeds in parallel
    # ===================================================================
    step_s["feeds_download"] = time.time()
    print("=" * 60)
    print("STEP 1: Downloading feeds")
    print("=" * 60)

    # --- Precheck: total feed size via HEAD (no download) ---
    total_size, unknown_count = _get_total_feed_size()
    size_cache = _load_size_cache()
    prev_total = size_cache.get("total_bytes")
    print(f"  Total feed size: {total_size:,} B ({unknown_count} unknown)")

    if unknown_count == 0 and prev_total is not None and total_size == prev_total:
        # Feeds unchanged (total weight identical) → keep existing source.json.
        print("  Feeds unchanged — keeping existing source.json, skipping pipeline.")
        _save_size_cache(total_size)
        return

    # --- Ping precheck: only download live feeds (parallel, 5s timeout) ---
    print("  Pinging feeds...")
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS_VERIFY) as ex:
        live = {f[0]: ok for f, ok in zip(FEEDS, ex.map(lambda f: ping(f[1]), FEEDS))}
    skipped = [s for s, ok in live.items() if not ok]
    if skipped:
        print(f"  {len(skipped)} feeds offline, skipping: {', '.join(skipped)}")
    entries = []
    feed_stats = {}
    to_download = [f for f in FEEDS if live.get(f[0])]
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS_DOWNLOAD) as executor:
        future_to_src = {
            executor.submit(load_feed, url, kind): src
            for src, url, kind, req in to_download
        }
        for src in skipped:
            feed_stats[src] = 0
        for future in concurrent.futures.as_completed(future_to_src):
            src = future_to_src[future]
            try:
                apps = future.result()
                feed_stats[src] = len(apps)
                entries.extend(normalize(a, src) for a in apps if isinstance(a, dict))
                print(f"  feed {src}: {len(apps)} apps")
            except Exception as e:
                feed_stats[src] = 0
                msg = str(e).splitlines()[0][:120]
                if any(nm == src for nm, _, _, req in FEEDS if req):
                    print(f"  WARNING: required feed {src} failed: {msg}")
                else:
                    print(f"  optional feed {src} unavailable: {msg}")
    # --- aresign live catalog (iosboom; GET-only API, loaded separately) ---
    try:
        are_apps = load_aresign_feed()
        feed_stats["aresign"] = len(are_apps)
        entries.extend(normalize(a, "aresign") for a in are_apps if isinstance(a, dict))
        print(f"  feed aresign: {len(are_apps)} apps (live catalog)")
    except Exception as e:
        feed_stats["aresign"] = 0
        print(f"  optional feed aresign unavailable: {str(e).splitlines()[0][:120]}")
    # --- local manual-import feed (extra_feeds.json; stable niches) ---
    try:
        ex_apps = load_local_extra()
        feed_stats["extra"] = len(ex_apps)
        entries.extend(normalize(a, "extra") for a in ex_apps if isinstance(a, dict))
        print(f"  feed extra: {len(ex_apps)} apps (local import)")
    except Exception as e:
        feed_stats["extra"] = 0
        print(f"  optional feed extra unavailable: {str(e).splitlines()[0][:120]}")
    # --- telegram channels (tg_feeds.json; snscrape public previews, last) ---
    try:
        tg_apps = load_telegram_feeds()
        feed_stats["telegram"] = len(tg_apps)
        entries.extend(normalize(a, "telegram") for a in tg_apps if isinstance(a, dict))
        print(f"  feed telegram: {len(tg_apps)} apps (snscrape channels)")
    except Exception as e:
        feed_stats["telegram"] = 0
        print(f"  optional feed telegram unavailable: {str(e).splitlines()[0][:120]}")
    step_s["feeds_download"] = time.time() - step_s["feeds_download"]
    # Save new total size so next run can skip if nothing changed.
    _save_size_cache(total_size)

    # ===================================================================
    # Step 2: Quick dedupe by bundleIdentifier + first-bytes hash
    # ===================================================================
    step_s["quick_dedup"] = time.time()
    print("=" * 60)
    print("STEP 2: Quick deduplication (bundleId + first-bytes hash)")
    print("=" * 60)
    entries = _quick_dedup(entries)
    step_s["quick_dedup"] = time.time() - step_s["quick_dedup"]
    print(f"  Quick dedup done in {step_s['quick_dedup']:.1f}s, {len(entries)} entries after")

    # ===================================================================
    # Step 3: Nuanced dedupe by (feed-name + bundleId)
    # ===================================================================
    step_s["nuanced_dedup"] = time.time()
    print("=" * 60)
    print("STEP 3: Nuanced deduplication (same bid+name+version = same build)")
    print("=" * 60)
    merged = {}
    for e in entries:
        key = (e["bundleIdentifier"], (e["name"] or "").strip().lower(),
               str(e.get("version") or ""))
        m = merged.get(key)
        if m is None:
            m = e
            merged[key] = e
            continue
        # Keep the best ipa_url, size, version, developer, icon_url,
        # page_url, brief; concatenate src lists
        if not m["ipa_url"] and e["ipa_url"]:
            m["ipa_url"], m["src"] = e["ipa_url"], e["src"]
        m["size"] = max(m["size"] or 0, e["size"] or 0)
        m["version"] = m["version"] or e["version"]
        m["developer"] = m["developer"] or e["developer"]
        m["icon_url"] = m["icon_url"] or e["icon_url"]
        m["brief"] = m.get("brief") or e.get("brief") or ""
        if e["src"] not in m["src"]:
            m["src"] += "+" + e["src"]

    allapps = sorted(merged.values(), key=lambda x: (x["name"] or "").lower())
    # display_bid is read throughout Steps 4–5; default it to bundleIdentifier
    for a in allapps:
        a.setdefault("display_bid", a["bundleIdentifier"])
    step_s["nuanced_dedup"] = time.time() - step_s["nuanced_dedup"]
    print(f"  Nuanced dedup done in {step_s['nuanced_dedup']:.1f}s, {len(allapps)} unique apps")
    print(f"  Total unique: {len(allapps)} | with direct URL: {sum(1 for a in allapps if a['ipa_url'])}")

    # ===================================================================
    # Step 4: Verify URLs in parallel
    # ===================================================================
    step_s["url_verification"] = time.time()
    print("=" * 60)
    print("STEP 4: URL verification (HEAD requests)")
    print("=" * 60)
    verified_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with_url = [a for a in allapps if a["ipa_url"]]
    if skip_verify:
        for a in allapps:
            a["status"], a["checked_size"] = "unverified", 0
    else:
        print(f"  Verifying {len(with_url)} URLs (workers={MAX_WORKERS_VERIFY})...")
        step_s["url_verification_start"] = time.time()
        with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS_VERIFY) as ex:
            for i, (a, (code, size)) in enumerate(
                zip(with_url, ex.map(
                    lambda x: range_check(x["ipa_url"])
                    if (x["ipa_url"] or "").startswith(ARESIGN_DL_PREFIX)
                    else head_check(x["ipa_url"]),
                    with_url)), 1
            ):
                if 200 <= code < 300:
                    a["status"], a["checked_size"] = "live", size
                elif code:
                    a["status"], a["checked_size"] = "dead", 0
                else:
                    a["status"], a["checked_size"] = "unverified", 0
                if i % 500 == 0:
                    print(f"    {i}/{len(with_url)}", flush=True)
        step_s["url_verification"] = time.time() - step_s["url_verification_start"]
        print(f"  URL verification done in {step_s['url_verification']:.0f}s")

    live = [a for a in with_url if a["status"] == "live"]
    dead = [a for a in with_url if a["status"] == "dead"]
    unverified = len(with_url) - len(live) - len(dead)
    print(f"  live: {len(live)} | dead: {len(dead)} | unverified: {unverified}")

    # Apps without ipa_url were never verified; default their status so data.json can read it.
    for a in allapps:
        a.setdefault("status", "unverified")
        a.setdefault("checked_size", 0)

    # ===================================================================
    # Step 5: Generate source.json and data.json
    # ===================================================================
    step_s["overall_end"] = time.time()
    print("=" * 60)
    print("STEP 5: Generating source.json and data.json")
    print("=" * 60)

    # source.json — AltStore v2, live apps only
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    ordered_live, pinned_missing = order_source(
        live, load_pinned(), load_groups()
    )
    if pinned_missing:
        print("  pinned names not found in live set (skipped):", pinned_missing)
    source = {
        "name": "IPA Hub",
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
            "subtitle": subtitle or "live · verified",
            "iconURL": icon_url,
            "bundleIdentifier": a["display_bid"],
            "type": 2,
            "src": a.get("src") or "",
            "developer": a.get("developer") or "",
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

    # ===================================================================
    # web/data.json — everything with a URL, status included
    # ===================================================================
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
        },
        "apps": [
            {
                **{k: a[k] for k in (
                    "name", "bundleIdentifier", "developer", "version", "size",
                    "ipa_url", "page_url", "icon_url", "status", "src")},
                "display_name": name_with_flags(a),
                "display_bid": a.get("display_bid") or a["bundleIdentifier"],
                "brief": a.get("brief") or ""
            }
            for a in data_apps
        ],
    }
    with open("data.json", "w") as f:
        json.dump(data, f, separators=(",", ":"), ensure_ascii=False)

    # ===================================================================
    # Step 6: Overall timing summary
    # ===================================================================
    print()
    print("=" * 60)
    print("TIMING SUMMARY")
    print("=" * 60)
    print(f"  Overall total: {step_s['overall_end'] - step_s['overall_start']:.1f}s")
    print(f"  Feeds download:      {step_s['feeds_download']:.1f}s")
    print(f"  Quick dedup:         {step_s['quick_dedup']:.1f}s")
    print(f"  Nuanced dedup:       {step_s['nuanced_dedup']:.1f}s")
    print(f"  URL verification:    {step_s['url_verification']:.1f}s")
    print()
    print(f"  Results: {len(live)} live | {len(dead)} dead | {unverified} unverified")
    print(f"           {sum(1 for a in allapps if a['hacked'])} hacked | {sum(1 for a in allapps if a['kamo'])} kamo")
    print("=" * 60)

    # Save run log with timing
    log_path = "run_log.txt"
    log_entries = [
        f"IPA Hub Update Run Log",
        "=" * 25,
        f"Timestamp: {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
        "",
        "Performance Timing:",
        f"  Feeds downloaded: {step_s['feeds_download']:.1f}s",
        f"  Quick dedup: {step_s['quick_dedup']:.1f}s",
        f"  Nuanced dedup: {step_s['nuanced_dedup']:.1f}s (approx)",
        f"  URL verification: {step_s['url_verification']:.0f}s",
        "",
        "Results:",
        f"  Total unique apps: {len(allapps)}",
        f"  With direct URL: {len(with_url)}",
        f"  Live: {len(live)}",
        f"  Dead: {len(dead)}",
        f"  Unverified: {unverified}",
        f"  Hacked: {sum(1 for a in allapps if a['hacked'])}",
        f"  Kamo: {sum(1 for a in allapps if a['kamo'])}",
        "",
        f"Feeds stats: {json.dumps(feed_stats, indent=2)}",
        "",
        f"Git commit: {'yes' if not skip_verify else 'no (--skip-verify used)'}",
    ]
    with open(log_path, 'w') as f:
        f.write('\n'.join(log_entries) + '\n')


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    main()