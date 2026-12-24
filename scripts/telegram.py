#!/usr/bin/env python3
"""Telegram channel feed via snscrape (public previews, no credentials).

Reads the channel list from ``tg_feeds.json`` (repo root), scrapes each
channel's recent public-preview posts with the ``snscrape`` library, and
keeps only STABLE download links (GitHub release .ipa/.tipa assets, direct
.ipa/.tipa URLs).  Ephemeral Telegram CDN links (telesco.pe, tg://) are
dropped — they expire and cannot be embedded in ``source.json``.

Design notes
------------
* **No login.** snscrape's telegram scraper only reads the public web
  preview (``t.me/s/<channel>``), so it needs no api_id/api_hash/phone.
  Channels that have disabled the web preview simply yield nothing.
* **Python 3.12+ shim.** snscrape loads its modules through the removed
  ``FileFinder.find_module`` API. We patch that at runtime (no-op on older
  interpreters) so the same file works both locally and in CI.
* **Graceful degradation.** If snscrape is not installed on the runner,
  this returns ``[]`` and the rest of the pipeline runs untouched.

Channel list + per-channel caps live in ``tg_feeds.json`` (the "feeds"
file); this module is the "script that fetches the messages".
"""

import importlib.machinery
import importlib
import itertools
import json
import os
import re
import time
import urllib.error
import urllib.request
import concurrent.futures

# The channel list / caps live in this repo-root file (the "feeds" file).
TG_FEEDS = "tg_feeds.json"
MAX_WORKERS_TG = 16  # benchmark 2026-12: 16 workers → 5.1 min vs 6.2 (4); el tail lo marca el canal más grande
DEFAULT_MAX_RESULTS = 0   # 0 = full history per channel (benchmark: ~5 min, 16 workers)
CHANNEL_TIMEOUT = 600     # safety cap per channel; a stuck channel is dropped, not fatal
GITHUB_API = "https://api.github.com"
# Token file next to the checkout (the pipeline runs from the repo root)
GITHUB_API_TOKEN_FILE = os.path.join(os.getcwd(), ".secret", "gh_token")

# Links that expire or are not plain file downloads -> skip.
EPHEMERAL_RE = re.compile(
    r"(telesco\.pe|files\.t\.me|tg://|t\.me/|telegram\.org|/photos/|/files/|"
    r"drive\.google|mega\.nz)", re.I)
IPARE = re.compile(r"\.ipa\b|\.tipa\b", re.I)
URL_RE = re.compile(r"https?://[^\s\"'<>)\]]+")
# GitHub repo / releases page (no /download/ segment yet).
GH_REPO_RE = re.compile(
    r"https://github\.com/([A-Za-z0-9._-]+/[A-Za-z0-9._-]+)(?:/releases/[^/]*)?")


# ---------------------------------------------------------------------------
# snscrape import + Python 3.12 compatibility shim
# ---------------------------------------------------------------------------

def _apply_snscrape_py312_shim():
    """Restore ``FileFinder.find_module`` for Python 3.12+ (no-op before 3.12).

    snscrape's module loader calls ``importer.find_module(name).load_module(name)``,
    an API removed from ``importlib.machinery.FileFinder`` in 3.12. This tiny
    shim re-adds a compatible method so ``import snscrape`` succeeds without
    editing the installed package (which is what a CI runner needs)."""
    finder_cls = importlib.machinery.FileFinder
    if hasattr(finder_cls, "find_module"):
        return  # older interpreter: API still present, nothing to do

    def find_module(self, fullname, path=None):
        class _Stub:
            def load_module(self, name):
                return importlib.import_module(name)
        return _Stub()

    finder_cls.find_module = find_module


def _snscrape_modules():
    """Import and return ``snscrape.modules``; ``None`` if unavailable."""
    try:
        _apply_snscrape_py312_shim()
        import snscrape.modules as mods
        return mods
    except Exception:
        return None


# ---------------------------------------------------------------------------
# public entry point
# ---------------------------------------------------------------------------

def load_telegram_feeds():
    """Scrape the channels listed in ``tg_feeds.json`` and return app dicts.

    Returns a list of dicts in the same shape the pipeline's ``normalize``
    expects: name, subtitle, iconURL, type, src, developerName, version,
    size, downloadURL.  Duplicates (same download URL from several posts or
    channels) are collapsed; the first channel that produced a link keeps it.
    """
    cfg_path = os.path.join(os.getcwd(), TG_FEEDS)
    if not os.path.exists(cfg_path):
        return []
    try:
        cfg = json.load(open(cfg_path))
    except Exception:
        return []
    channels = [str(c).strip() for c in cfg.get("channels", []) if str(c).strip()]
    if not channels:
        return []
    mods = _snscrape_modules()
    if mods is None:
        print("  telegram: snscrape not available on this runner — skipping")
        return []
    max_results = int(cfg.get("max_results", DEFAULT_MAX_RESULTS))
    chan_timeout = int(cfg.get("channel_timeout", CHANNEL_TIMEOUT))
    tg = getattr(mods, "telegram", None)
    scraper_cls = getattr(tg, "TelegramChannelScraper", None)
    if scraper_cls is None:
        print("  telegram: snscrape telegram module not found — skipping")
        return []

    def scrape_channel(chan):
        """Scrape a channel's posts; return link lists.

        ``max_results <= 0`` reads the FULL public history.  A channel whose
        history is huge or hangs beyond ``chan_timeout`` is dropped
        (its links are lost) instead of blocking the whole run."""
        try:
            scraper = scraper_cls(chan)
            items = scraper.get_items()
            if max_results > 0:
                items = itertools.islice(items, max_results)
            posts = list(items)
        except Exception:
            return []
        links = []
        for p in posts:
            links.extend(p.outlinks or [])
            links.extend(URL_RE.findall(p.content or ""))
        return links

    # Collect (per-channel) link sets in parallel, keeping the channel name
    # that first produced each link so attribution survives dedup.
    channel_links = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS_TG) as ex:
        futs = {ex.submit(scrape_channel, c): c for c in channels}
        for fut in concurrent.futures.as_completed(futs):
            chan = futs[fut]
            try:
                links = fut.result(timeout=chan_timeout)
            except concurrent.futures.TimeoutError:
                print(f"  telegram: @{chan} exceeded {chan_timeout}s — dropped")
                continue
            if links:
                channel_links[chan] = links
            time.sleep(0.5)  # small gap between channels (politeness)

    # De-duplicate URLs across channels (first producer wins).
    seen_urls = {}
    for chan, links in channel_links.items():
        for link in links:
            if link in seen_urls:
                continue
            seen_urls[link] = chan

    return _links_to_apps(seen_urls)


# ---------------------------------------------------------------------------
# link -> stable app resolution
# ---------------------------------------------------------------------------

def _gh_headers():
    hdr = {"User-Agent": "ipa-hub-updater"}
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        try:
            token = open(GITHUB_API_TOKEN_FILE).read().strip()
        except Exception:
            token = ""
    if token:
        hdr["Authorization"] = f"token {token}"
    return hdr


def _latest_ipa_asset(repo):
    """Return ``(url, size, tag, app_name)`` for *repo*'s newest .ipa/.tipa.

    Tries ``/releases/latest`` first, then scans the first ten releases
    (covers repos whose newest release is a pre-release).  ``None`` when the
    repo has no IPA asset (e.g. it ships only ``.deb`` tweaks)."""
    headers = _gh_headers()
    candidates = []
    try:
        req = urllib.request.Request(
            f"{GITHUB_API}/repos/{repo}/releases/latest", headers=headers)
        d = json.load(urllib.request.urlopen(req, timeout=20))
        candidates.append(d)
    except (urllib.error.URLError, urllib.error.HTTPError,
            json.JSONDecodeError, KeyError):
        pass
    if not candidates:
        try:
            req = urllib.request.Request(
                f"{GITHUB_API}/repos/{repo}/releases?per_page=10", headers=headers)
            candidates = json.load(urllib.request.urlopen(req, timeout=20))
        except (urllib.error.URLError, urllib.error.HTTPError,
                json.JSONDecodeError):
            return None
    for rel in candidates:
        if not isinstance(rel, dict):
            continue
        for a in rel.get("assets", []):
            if IPARE.search(a.get("name", "")):
                return (a["browser_download_url"], a.get("size", 0),
                        rel.get("tag_name", ""), repo.rsplit("/", 1)[1])
    return None


def _direct_ipa_meta(fname):
    """Derive a display name + version from a direct ``*.ipa`` file name.

    Returns ``None`` for names we cannot read sensibly (timestamped uploads
    like ``20261209-204209-ab12.ipa`` or bare hex-hash files) so they do
    not pollute the database with garbage entries."""
    base = fname.split("?")[0].rsplit("/", 1)[-1]
    if re.match(r"^\d{8}", base) or re.fullmatch(r"[0-9a-f]{24,}\.(?:ipa|tipa)",
                                                  base, re.I):
        return None
    ver_m = re.search(r"v?(\d[\d.]*)", base)
    version = ver_m.group(1) if ver_m else ""
    stem = re.sub(r"[-_. ]?(?:unsigned|signed|latest|v?\d[\d.]*)\.(?:ipa|tipa)$",
                  "", base, flags=re.I).strip(" -_.")
    name = re.sub(r"[-_]+", " ", stem).strip().title() or base
    return name, version


def _links_to_apps(seen_urls):
    """Turn a ``{url: channel}`` map into pipeline-ready app dicts."""
    out = []
    gh_futures = []  # (index-allocated later); resolve github links w/ API

    # Phase 1: classify each link; remember which need a GitHub API call.
    resolved = []
    for link in seen_urls:
        if EPHEMERAL_RE.search(link):
            continue
        entry = None
        if IPARE.search(link):
            meta = _direct_ipa_meta(link)
            if meta is None:
                continue  # timestamped/hashed filename: no usable name
            name, version = meta
            entry = (name, link, 0, version, "")
        else:
            m = GH_REPO_RE.match(link)
            if m:
                gh_futures.append((m.group(1), seen_urls[link]))
                continue
        if entry and entry[0]:
            resolved.append((*entry, seen_urls[link]))
    # Phase 2: resolve the GitHub links in parallel.
    def resolve_gh(repo_chan):
        repo, chan = repo_chan
        r = _latest_ipa_asset(repo)
        if not r:
            return None
        url, size, version, app_name = r
        owner = repo.rsplit("/", 1)[0]
        return (app_name, url, size, version, owner, chan)

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        for res in ex.map(resolve_gh, gh_futures):
            if res:
                resolved.append(res)

    # Phase 3: dedupe by download URL, emit dicts.
    by_url = {}
    for name, url, size, version, dev, chan in resolved:
        if not name or url in by_url:
            continue
        bid = re.sub(r"[^a-z0-9.]+", "-", name.lower()).strip("-")
        by_url[url] = {
            "name": name,
            "subtitle": f"From Telegram channel @{chan}.",
            "iconURL": "",
            "bundleIdentifier": bid,
            "type": 2,
            "src": "t@" + chan,
            "developerName": dev,
            "size": size or 0,
            "version": version,
            "downloadURL": url,
        }
    out = list(by_url.values())
    return out
