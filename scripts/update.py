#!/usr/bin/env python3
"""Refresh the IPA list: download iosboom feeds + Kamo direct feeds, dedupe,
verify download URLs, and regenerate source.json (AltStore v2) + web/data.json.

Run: python3 scripts/update.py [--skip-verify]
"""
import json
import re
import sys
import time
import urllib.error
import urllib.request
import concurrent.futures
from datetime import datetime, timezone

UA = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15"}

# (name, url, kind) — kind "dict.apps" or "dict.categories"
FEEDS = [
    # required (iosboom default feeds)
    ("ipaomtk", "https://raw.githubusercontent.com/drphe/KhoIPA/main/upload/ipaomtk.json", "dict.apps", True),
    ("buildstore", "https://raw.githubusercontent.com/drphe/KhoIPA/refs/heads/main/upload/repo.buildstore.json", "dict.apps", True),
    ("apptesters", "https://repository.apptesters.org/apps.json", "dict.apps", True),
    ("nabzclan", "https://appstore.nabzclan.vip/repos/scarlet.php", "dict.categories", True),
    # optional: Kamo direct-link feeds (flekstore / fastsign / unkeyapp URLs)
    ("lite", "https://raw.githubusercontent.com/drphe/KhoIPA/main/upload/repo.lite.json", "dict.apps", False),
    ("flekstore", "https://raw.githubusercontent.com/drphe/KhoIPA/main/upload/repo.flekstore.json", "dict.apps", False),
    ("unkeyapp", "https://raw.githubusercontent.com/drphe/KhoIPA/main/upload/repo.unkeyapp.json", "dict.apps", False),
    # optional (dead today, but retried every run)
    ("ucerts", "https://repo.ucerts.io/apps.json", "dict.apps", False),
    ("minoa", "https://raw.githubusercontent.com/M1noa/Sideload-Tools/main/merged-apps-original-links-no-pal.json", "dict.apps", False),
]
NABZCLAN_CATEGORIES = ["Tweaked", "Utilities", "Games", "Newly Added"]

HACK_RE = re.compile(
    r"\b(crack|cracked?|modded?|mod menu|hack(ed|s)?|tweak(ed|s)?|unlocked?|"
    r"no ads?|adblock|subscription unlocked|free premium|vip|god ?mode|auto ?win|"
    r"cheat|infinite|unlimited|lifetime|jailbreak|free i?n-?app purchases|bypass)\b",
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


def entry_urls(a):
    cands = [a.get("downloadURL") or a.get("down") or ""]
    cands += [v.get("downloadURL") or "" for v in (a.get("versions") or []) if isinstance(v, dict)]
    for c in cands:
        if isinstance(c, str) and c.startswith("http"):
            return c
    return None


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
        "page_url": f"https://builds.io/apps/{a.get('bundleIdentifier')}" if a.get("bundleIdentifier") else None,
        "icon_url": a.get("iconURL") or a.get("icon") or "",
        "hacked": hacked,
        "kamo": kamo,
        "src": src,
    }


def head_check(url, timeout=30, retries=2):
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, method="HEAD", headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return 200, int(r.headers.get("Content-Length") or 0)
        except urllib.error.HTTPError as e:
            return e.code, 0
        except Exception:
            if attempt < retries - 1:
                time.sleep(1.5 * (attempt + 1))
    return 0, 0


def main():
    skip_verify = "--skip-verify" in sys.argv

    # 1) download feeds
    entries = []
    feed_stats = {}
    for src, url, kind, required in FEEDS:
        try:
            apps = load_feed(url, kind)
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

    # 2) dedupe by bundleIdentifier (prefer entry with ipa_url, merge srcs)
    merged = {}
    for e in entries:
        bid = e["bundleIdentifier"]
        m = merged.get(bid)
        if m is None:
            merged[bid] = e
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
        if e["src"] not in m["src"]:
            m["src"] += "+" + e["src"]

    allapps = sorted(merged.values(), key=lambda x: (x["name"] or "").lower())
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
    source = {
        "name": "iosboom + Kamo — Verified Downloadable IPAs",
        "identifier": "com.luxder.iosboom-verified",
        "apiVersion": "v2",
        "subtitle": f"{len(live)} modded iOS apps with verified direct download links (auto-updated daily)",
        "apps": [],
    }
    for a in live:
        source["apps"].append({
            "name": a["name"] or a["bundleIdentifier"],
            "iconURL": a["icon_url"],
            "bundleIdentifier": a["bundleIdentifier"],
            "type": 2,
            "versions": [{
                "version": a["version"] or "1.0",
                "date": today,
                "size": a["checked_size"] or a["size"] or 0,
                "downloadURL": a["ipa_url"],
            }],
        })
    with open("source.json", "w") as f:
        json.dump(source, f, indent=1, ensure_ascii=False)

    # 5) web/data.json — everything with a URL, status included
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
            {k: a[k] for k in ("name", "bundleIdentifier", "developer", "version", "size",
                               "ipa_url", "page_url", "icon_url", "status", "hacked", "kamo", "src")}
            for a in allapps if a.get("ipa_url") or a.get("page_url")
        ],
    }
    import os
    os.makedirs("web", exist_ok=True)
    with open("web/data.json", "w") as f:
        json.dump(data, f, separators=(",", ":"), ensure_ascii=False)

    print(f"wrote source.json ({len(live)} apps) and web/data.json ({len(data['apps'])} apps)")
    print(json.dumps(data["stats"], indent=1))


if __name__ == "__main__":
    main()
