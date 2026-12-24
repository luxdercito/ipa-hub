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
import threading
import time
from datetime import datetime, timedelta, timezone

from .config import (
    FEEDS, MAX_WORKERS_DOWNLOAD, MAX_WORKERS_VERIFY,
    ARESIGN_DL_PREFIX, ARESIGN_CATALOG_URL
)
from .feeds import (
    load_feed, fetch_json, fetch_delta_bz_info, load_aresign_feed,
    parse_aresign, load_local_extra,
    head_size
)
from .normalize import normalize, name_with_flags, status_emojis
from .dedup import _quick_dedup
from .head_check import head_check, range_check
from .telegram import load_telegram_feeds
from .order import order_source, load_pinned, load_groups

# --- Change-signature cache ("nothing changed -> skip") ---
SIZE_FILE = ".feed_size_cache.json"


def _get_total_feed_size():
    """HEAD all feeds in parallel, one pass.

    Each HEAD gives ``(content_length, live)``: the summed size, the count of
    feeds that report no size, the per-feed size dict, and which feeds are
    up — the last replaces a separate ping precheck over the same 56 HEADs."""
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS_VERIFY) as ex:
        results = list(ex.map(lambda f: head_size(f[1]), FEEDS))
    sizes = [s for s, _ in results]
    total = sum(s for s in sizes if s > 0)
    return total, sum(1 for s in sizes if s < 0), \
        {f[0]: s for f, (s, _) in zip(FEEDS, results)}, \
        {f[0]: ok for f, (_, ok) in zip(FEEDS, results)}


def _load_size_cache():
    try:
        with open(SIZE_FILE, "r") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_size_cache(sig):
    try:
        persist = {k: v for k, v in sig.items() if k != "aresign_data"}
        with open(SIZE_FILE, "w") as f:
            json.dump({**persist, "updated_at":
                       datetime.now(timezone.utc).isoformat(timespec="seconds")}, f)
    except Exception:
        pass


def _get_change_signature():
    """Fingerprint of everything the pipeline consumes.

    Web feeds only report a HEAD size, but aressign is GET-only (its HEAD
    is a 404) and the local import never touches the web, so the signature
    also hashes the aressign catalog and the size of ``extra_feeds.json``.
    A failed catalog fetch forces a pipeline run."""
    total, unknown, per_feed, live = _get_total_feed_size()
    ares = None
    ares_data = None
    try:
        data = fetch_json(ARESIGN_CATALOG_URL, timeout=60, attempts=1)
        ares_data = data
        ares = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:16]
    except Exception:
        print("  precheck: aressign catalog unavailable — pipeline will run")
    try:
        # hash content, not size: a same-length edit must also break the "unchanged" check
        extra = hashlib.sha256(open("extra_feeds.json", "rb").read()).hexdigest()[:16]
    except OSError:
        extra = ""
    # aresign_data rides in-memory only (it is stripped before the size cache
    # is written) so step 1 reuses this fetch instead of doing a second one
    return {"total_bytes": total, "unknown": unknown,
            "aresign": ares, "extra_hash": extra, "feeds": per_feed,
            "aresign_data": ares_data, "live": live}


def _is_new(app, today):
    """"new" = the file was RELEASED within the last 30 days: the Last-Modified
    date (``updated``) is inside the window. ETag changes are not enough — a
    CDN can refresh an old file and we would badge a year-old release as new.
    Apps without a file date are never marked new."""
    u = (app.get("updated") or "").strip()
    if not u:
        return False
    cutoff = (datetime.fromisoformat(today) - timedelta(days=30)).date().isoformat()
    return u[:10] >= cutoff


def _version_from_disposition(cd):
    """Version string out of a Content-Disposition filename
    (``InShot_2.1.0_Premium.ipa`` → ``2.1.0``); None when the filename
    carries no dotted number (``GTA5Port.ipa``)."""
    m = re.search(r"(?<![\d.])(\d+\.\d+(?:\.\d+)*)", cd or "")
    return m.group(1) if m else None


def _pick_version(declared, file_ver):
    """The file's version wins when the feed's is empty or a truncated
    prefix of it ("2.1" vs "2.1.0"); unrelated numbers never override
    (filenames carry arbitrary numbers — do not trust them blindly)."""
    if not file_ver:
        return declared
    if not declared or declared + "." in file_ver + ".":
        return file_ver
    return declared


def _atomic_write(path, data, **kw):
    """Write JSON via a temp file + rename: a crash never leaves *path* truncated."""
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, ensure_ascii=False, **kw)
    os.replace(tmp, path)


FEED_CACHE_DIR = ".feed_cache"


def _save_feed_cache(src, size, data):
    """Store a feed's apps on disk with the HEAD size they came at, so the
    next run re-downloads only when the size changed."""
    os.makedirs(FEED_CACHE_DIR, exist_ok=True)
    _atomic_write(os.path.join(FEED_CACHE_DIR, src + ".json"),
                  {"size": size, "data": data}, separators=(",", ":"))


def _load_feed_cache(src):
    """Previously stored apps for *src* (or None on first run / bad file)."""
    try:
        with open(os.path.join(FEED_CACHE_DIR, src + ".json")) as f:
            return json.load(f)
    except Exception:
        return None


def _needs_verify(app, changed_feeds, prev_bids):
    """Re-verify an app only when it is new, or when one of its source feeds
    was re-downloaded this cycle.  Apps that come from cached (unchanged)
    feeds keep their previous cycle's verification."""
    bid = app.get("display_bid") or app.get("bundleIdentifier") or ""
    if bid not in prev_bids:
        return True
    toks = [t for t in (app.get("src") or "").split("+") if t]
    return any(t in changed_feeds for t in toks) or any(t.startswith("t@") for t in toks)


def _bg_task(fn):
    """Run *fn* in a daemon thread; returns ``(thread, result_dict)``.
    Independent work (telegram scrape, delta.bz) overlaps the main pipeline
    instead of serializing the whole run; exceptions land in the dict."""
    res = {}

    def run():
        try:
            res["result"] = fn()
        except Exception as e:
            res["error"] = e
            res["result"] = None
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t, res


def _nuanced_dedup(entries):
    """Collapse entries that name the same build
    (bundleIdentifier, lowercase name, version).  Keeps the first download
    URL, the largest size, token-joined ``src``; defaults ``display_bid``."""
    merged = {}
    for e in entries:
        key = (e["bundleIdentifier"], (e["name"] or "").strip().lower(),
               str(e.get("version") or ""))
        m = merged.get(key)
        if m is None:
            merged[key] = e
            continue
        # Keep the best ipa_url, size, version, developer, icon_url,
        # page_url, brief; concatenate src lists
        if not m["ipa_url"] and e["ipa_url"]:
            m["ipa_url"] = e["ipa_url"]
        m["size"] = max(m["size"] or 0, e["size"] or 0)
        m["version"] = m["version"] or e["version"]
        m["developer"] = m["developer"] or e["developer"]
        m["icon_url"] = m["icon_url"] or e["icon_url"]
        m["brief"] = m.get("brief") or e.get("brief") or ""
        # a build modded by any feed's metadata is modded
        m["hacked"] = bool(m.get("hacked")) or bool(e.get("hacked"))
        # exact-token test: a substring check on the joined string misses
        # feed names like wuxu2 inside wuxu
        if e["src"] and e["src"] not in m["src"].split("+"):
            m["src"] += "+" + e["src"]
    allapps = sorted(merged.values(), key=lambda x: (x["name"] or "").lower())
    for a in allapps:
        a.setdefault("display_bid", a["bundleIdentifier"])
    return allapps


def _apply_verify_result(a, r, prev_live_apps):
    """Apply one URL-check result to *a*: file metadata (updated/etag), the
    file's own version (N4), and the live/dead/unverified status (N1: a 200
    that serves an HTML page is not a valid IPA download)."""
    code, size = r["status"], r["size"]
    a["updated"], a["etag"] = r["updated"], r["etag"]
    dv = _version_from_disposition(r.get("content_disposition"))
    if dv:
        a["version"] = _pick_version(a.get("version") or "", dv)
    if 200 <= code < 300 and not r["content_type"].lower().startswith("text/html"):
        a["status"], a["checked_size"] = "live", size
    elif code:
        a["status"], a["checked_size"] = "dead", 0
    else:
        # network failure: an app that was live in the previous source.json
        # keeps its status; a new one is "unverified"
        prev_status = prev_live_apps.get(a.get("display_bid") or "", {}).get("status")
        a["status"], a["checked_size"] = ("live", size) if prev_status == "live" \
            else ("unverified", 0)


def _pick_urls_to_verify(apps, checked, changed_feeds, prev_bids):
    """URLs that still need a fresh check: not checked this run yet, and
    belonging to a new app, an app from a re-downloaded feed, or a
    telegram-sourced app (always re-checked — it is the newest data)."""
    out = []
    for a in apps:
        u = a.get("ipa_url")
        if not u or u in checked:
            continue
        if _needs_verify(a, changed_feeds, prev_bids):
            out.append(u)
    return out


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

    # --- Precheck: did anything the pipeline consumes change? (no download) ---
    sig = _get_change_signature()
    prev = _load_size_cache()
    print(f"  Total feed size: {sig['total_bytes']:,} B ({sig['unknown']} unknown)")

    unchanged = (sig["unknown"] == 0 and sig["aresign"] is not None
                 and all(prev.get(k) == sig[k]
                         for k in ("total_bytes", "aresign", "extra_hash",
                                   "feeds", "live")))
    if unchanged:
        # Nothing changed — keep existing source.json.
        print("  Feeds unchanged — keeping existing source.json, skipping pipeline.")
        _save_size_cache(sig)
        return

    # --- liveness precheck: reuse the HEAD pass the signature just did ---
    live = sig["live"]
    skipped = [s for s, ok in live.items() if not ok]
    if skipped:
        print(f"  {len(skipped)} feeds offline, skipping: {', '.join(skipped)}")
        if any(nm in skipped for nm, _, _, req in FEEDS if req):
            # publishing source.json without a REQUIRED feed is degraded data — fail, don't commit
            sys.exit(1)
    entries = []
    feed_stats = {}
    changed_feeds = set()
    # delta.bz and the ~5 min telegram scrape are independent of the web
    # pipeline: run them in daemon threads, collected when a step needs them
    tg_h, tg_t = _bg_task(load_telegram_feeds)
    delta_h, delta_t = _bg_task(fetch_delta_bz_info)
    to_download = []
    for src in skipped:
        feed_stats[src] = 0
    # size-gated downloads: a feed whose HEAD size is unchanged since the last
    # run is served from the local cache, no download
    for src, url, kind, req in FEEDS:
        if not live.get(src):
            continue
        size = sig["feeds"].get(src, -1)
        cached = _load_feed_cache(src)
        if size > 0 and cached is not None and cached.get("size") == size:
            apps = cached["data"]
            feed_stats[src] = len(apps)
            entries.extend(normalize(a, src) for a in apps if isinstance(a, dict))
            print(f"  feed {src}: {len(apps)} apps (cache, size {size:,})")
            continue
        to_download.append((src, url, kind, req))
        print(f"  feed {src}: size {size:,} — re-downloading")
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS_DOWNLOAD) as executor:
        future_to_src = {
            executor.submit(load_feed, url, kind): src
            for src, url, kind, req in to_download
        }
        for future in concurrent.futures.as_completed(future_to_src):
            src = future_to_src[future]
            try:
                apps = future.result()
                feed_stats[src] = len(apps)
                changed_feeds.add(src)
                _save_feed_cache(src, sig["feeds"].get(src, -1), apps)
                entries.extend(normalize(a, src) for a in apps if isinstance(a, dict))
                print(f"  feed {src}: {len(apps)} apps (downloaded)")
            except Exception as e:
                feed_stats[src] = 0
                msg = str(e).splitlines()[0][:120]
                if any(nm == src for nm, _, _, req in FEEDS if req):
                    # publishing source.json without a REQUIRED feed is degraded data — fail, don't commit
                    print(f"  ERROR: required feed {src} failed: {msg}")
                    sys.exit(1)
                print(f"  optional feed {src} unavailable: {msg}")
    # --- aresign live catalog (iosboom; GET-only API, loaded separately) ---
    # Reuse the catalog the precheck already fetched (in-memory); fall back
    # to the size-cache, then to a fresh fetch
    are_cached = _load_feed_cache("aresign")
    if sig.get("aresign_data") is not None:
        are_apps = parse_aresign(sig["aresign_data"])
        _save_feed_cache("aresign", sig.get("aresign"), are_apps)
        feed_stats["aresign"] = len(are_apps)
        entries.extend(normalize(a, "aresign") for a in are_apps if isinstance(a, dict))
        print(f"  feed aresign: {len(are_apps)} apps (precheck fetch)")
    elif (sig.get("aresign") and are_cached is not None
          and are_cached.get("size") == sig["aresign"]):
        are_apps = are_cached["data"]
        feed_stats["aresign"] = len(are_apps)
        entries.extend(normalize(a, "aresign") for a in are_apps if isinstance(a, dict))
        print(f"  feed aresign: {len(are_apps)} apps (cache)")
    else:
        try:
            are_apps = load_aresign_feed()
            feed_stats["aresign"] = len(are_apps)
            _save_feed_cache("aresign", sig.get("aresign"), are_apps)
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
    # --- telegram: scraped in the background since the liveness precheck;
    # its apps are merged and URL-verified in wave 2, after the main pass ---
    step_s["feeds_download"] = time.time() - step_s["feeds_download"]
    # Save the signature so the next run can skip if nothing changed.
    _save_size_cache(sig)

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
    allapps = _nuanced_dedup(entries)

    # Snapshot of the previously published source.json: apps that were live
    # but are absent this cycle are PRESERVED (update, never rewrite)
    prev_live_apps = {}
    try:
        with open("source.json") as f:
            for a in json.load(f).get("apps", []):
                bid = a.get("bundleIdentifier") or ""
                if (a.get("versions") or [{}])[0].get("downloadURL"):
                    prev_live_apps[bid] = a
    except Exception:
        pass
    step_s["nuanced_dedup"] = time.time() - step_s["nuanced_dedup"]
    print(f"  Nuanced dedup done in {step_s['nuanced_dedup']:.1f}s, {len(allapps)} unique apps")
    print(f"  Total unique: {len(allapps)} | with direct URL: {sum(1 for a in allapps if a['ipa_url'])}")

    # ===================================================================
    # Step 4: Verify URLs in parallel
    # ===================================================================
    step_s["url_verification"] = time.time()
    print("=" * 60)
    print("STEP 4: URL verification (HEAD requests, 2 waves)")
    print("=" * 60)
    verified_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with_url = [a for a in allapps if a["ipa_url"]]
    # Incremental: only new apps (or apps whose feed was re-downloaded this
    # cycle) are re-verified; the rest keep their previous cycle's result
    prev_bids = {a.get("display_bid") or a.get("bundleIdentifier") or ""
                 for a in allapps}

    # The telegram scrape ran in the background during the pipeline — merge
    # it now, before any verification (its URLs are checked in wave 2)
    tg_h.join()
    tg_apps = tg_t.get("result")
    feed_stats["telegram"] = len(tg_apps or [])
    if tg_apps:
        tg_entries = [normalize(a, a.get("src") or "telegram")
                      for a in tg_apps if isinstance(a, dict)]
        allapps = _nuanced_dedup(allapps + tg_entries)
        with_url = [a for a in allapps if a["ipa_url"]]
        print(f"  feed telegram: {len(tg_apps)} apps, {len(allapps)} unique after merge")
    else:
        print(f"  feed telegram unavailable: {str(tg_t.get('error'))[:120]}")

    def run_wave(apps, label):
        """Check a wave's URLs in parallel (each URL once, even when several
        apps share it); returns ``{url: result}`` for the checked URLs."""
        urls, umap = [], {}
        for a in apps:
            u = a["ipa_url"]
            if u not in umap:
                umap[u] = a
                urls.append(u)
        if not urls:
            print(f"  {label}: nothing to check")
            return {}
        print(f"  {label}: {len(urls)} URLs (workers={MAX_WORKERS_VERIFY})")
        t0 = time.time()
        t_batch = time.time()
        BATCH = 1000
        results = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS_VERIFY) as ex:
            for i, (u, r) in enumerate(zip(urls, ex.map(
                    lambda x: range_check(x)
                    if x.startswith(ARESIGN_DL_PREFIX)
                    else head_check(x, retries=2), urls)), 1):
                results[u] = r
                _apply_verify_result(umap[u], r, prev_live_apps)
                if i % 500 == 0:
                    print(f"    {i}/{len(urls)} "
                          f"({i / max(0.001, time.time() - t0):.1f}/s)", flush=True)
                if i % BATCH == 0:
                    print(f"    batch of {i} done in {time.time() - t_batch:.1f}s",
                          flush=True)
                    t_batch = time.time()
        print(f"  {label} done in {time.time() - t0:.0f}s")
        return results

    if skip_verify:
        step_s["url_verification"] = 0.0
        for a in allapps:
            a["status"], a["checked_size"] = "unverified", 0
    else:
        step_s["url_verification_start"] = time.time()
        wave1 = [a for a in with_url if _needs_verify(a, changed_feeds, prev_bids)]
        results1 = run_wave(wave1,
                            f"wave 1 ({len(with_url) - len(wave1)} apps preserved)")
        # an app that needs checking but shares its URL with one already
        # checked in wave 1 inherits that result
        for a in wave1:
            if "status" not in a:
                _apply_verify_result(a, results1[a["ipa_url"]], prev_live_apps)
        wave2 = [a for a in with_url
                 if _needs_verify(a, changed_feeds, prev_bids)
                 and a["ipa_url"] not in results1]
        results2 = run_wave(wave2, "wave 2 (new/telegram-only URLs)")
        for a in wave2:
            if "status" not in a:
                _apply_verify_result(a, results2[a["ipa_url"]], prev_live_apps)
        # apps not re-verified this cycle: carry their live status forward
        # from the previous source.json (update, never rewrite)
        carried = 0
        for a in with_url:
            if "status" in a:
                continue
            if a.get("display_bid") in prev_live_apps:
                a["status"], a["checked_size"] = "live", 0
                carried += 1
            else:
                a["status"], a["checked_size"] = "unverified", 0
        step_s["url_verification"] = time.time() - step_s["url_verification_start"]
        print(f"  URL verification done in {step_s['url_verification']:.0f}s "
              f"({carried} live apps carried over)")

    live = [a for a in with_url if a["status"] == "live"]
    dead = [a for a in with_url if a["status"] == "dead"]
    unverified = len(with_url) - len(live) - len(dead)
    print(f"  live: {len(live)} | dead: {len(dead)} | unverified: {unverified}")

    # Apps without ipa_url were never verified; default their status so data.json can read it.
    for a in allapps:
        a.setdefault("status", "unverified")
        a.setdefault("checked_size", 0)
        a.setdefault("updated", "")
        a.setdefault("etag", "")

    # N5: "new" = the file was released within the last 30 days
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    for a in allapps:
        a["new"] = _is_new(a, today)
    print(f"  new apps this cycle: {sum(1 for a in allapps if a['new'])}")

    # ===================================================================
    # Step 5: Generate source.json and data.json
    # ===================================================================
    step_s["overall_end"] = time.time()
    print("=" * 60)
    print("STEP 5: Generating source.json and data.json")
    print("=" * 60)

    # source.json — AltStore v2, live apps only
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

    # delta.bz was scraped in the background thread since step 1; collect it
    delta_h.join()
    delta_bz_ver, delta_bz_ipa = delta_t.get("result") or (None, None)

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
            "updated": a.get("updated") or "",
            "etag": a.get("etag") or "",
            "new": a.get("new") or False,
            "versions": [{
                "version": app_ver,
                "date": today,
                "size": a["checked_size"] or a["size"] or 0,
                "localizedDescription": brief,
                "downloadURL": app_ipa,
            }],
        })

    # Preserve: apps that were live in the previous source.json but did not
    # re-appear this cycle (their feeds were unchanged) keep their previous
    # entry — the list is updated, never rewritten from scratch
    now_bids = {a["display_bid"] for a in final_live}
    preserved = 0
    for bid, pa in prev_live_apps.items():
        if bid in now_bids:
            continue
        # only keep it if none of its source feeds were re-downloaded this
        # cycle (a re-verified app that came back dead was dropped on purpose)
        toks = [t for t in (pa.get("src") or "").split("+") if t]
        if any(t in changed_feeds for t in toks) or any(t.startswith("t@") for t in toks):
            continue
        # old cycles embedded their rendered name (emoji suffix + a "(MOD)"
        # feed artifact in the name): strip both and re-render it the same
        # way fresh entries are built
        old = pa.get("name") or ""
        base = re.sub(r"[\u2699\ufe0f\U0001f7e2]*(?:\(\s*mods?\s*\))?[\u2699\ufe0f\U0001f7e2]*\s*$",
                      "", old, flags=re.I).rstrip()
        emo = ("⚙️" if "⚙" in old else "") + "🟢"
        pa["name"] = f"{base} {emo}" if base else old
        pa["new"] = _is_new(pa, today)
        source["apps"].append(pa)
        preserved += 1
    if preserved:
        print(f"  preserved {preserved} apps from the previous source.json")

    _atomic_write("source.json", source, indent=1)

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
                    "ipa_url", "page_url", "icon_url", "status", "src",
                    "updated", "etag", "new")},
                "display_name": name_with_flags(a),
                "display_bid": a.get("display_bid") or a["bundleIdentifier"],
                "brief": a.get("brief") or ""
            }
            for a in data_apps
        ],
    }
    _atomic_write("data.json", data, separators=(",", ":"))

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