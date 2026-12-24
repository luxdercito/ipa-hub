#!/usr/bin/env python3
"""Plain-assert tests for _quick_dedup. Run: python3 -m scripts.test_dedup"""

from .dedup import _quick_dedup


def _entry(bid, url, src="a", size=0):
    return {"bundleIdentifier": bid, "ipa_url": url, "src": src, "size": size}


def test_normalize_bid():
    """normalize derives bundleIdentifier from the name when the feed lacks one."""
    from .normalize import normalize
    assert normalize({"name": "Foo Bar"}, "x")["bundleIdentifier"] == "foo-bar"
    assert normalize({"name": "Esign IPA"}, "x")["bundleIdentifier"] == "esign-ipa"
    assert normalize({"name": ""}, "x")["bundleIdentifier"] == ""
    print("normalize bid tests OK")


def test_nuanced_dedup_and_pass2():
    """_nuanced_dedup merges entries (token-joined src, URL inheritance,
    display_bid default); _pick_urls_to_verify selects only the URLs that
    actually need a fresh check (new apps, changed feeds, telegram tokens)."""
    from .main import _nuanced_dedup, _pick_urls_to_verify
    # full canonical shape (what normalize() always produces)
    e1 = {"bundleIdentifier": "com.x", "name": "App", "version": "1",
          "ipa_url": "", "src": "accretion", "size": 0, "developer": "",
          "icon_url": "", "brief": ""}
    e2 = {"bundleIdentifier": "com.x", "name": "App", "version": "1",
          "ipa_url": "https://h/a.ipa", "src": "t@kamohacks", "size": 5,
          "developer": "", "icon_url": "", "brief": ""}
    out = _nuanced_dedup([e1, e2])
    assert len(out) == 1, out
    m = out[0]
    assert m["src"] == "accretion+t@kamohacks", m["src"]
    assert m["ipa_url"] == "https://h/a.ipa", "URL inherited from the second entry"
    assert m["display_bid"] == "com.x"

    prev_bids = {"com.y"}
    same = {"display_bid": "com.y", "src": "sidestore", "ipa_url": "https://h/b"}
    # already-checked URL of an unchanged app -> carried, not re-checked
    assert _pick_urls_to_verify([same], {"https://h/b"}, set(), prev_bids) == []
    # but the same app from a RE-downloaded feed must be re-checked
    assert _pick_urls_to_verify([same], {}, {"sidestore"}, prev_bids) == ["https://h/b"]
    # a telegram-sourced app always re-checks
    tg = {"display_bid": "com.x", "src": "accretion+t@kamohacks", "ipa_url": "https://h/c"}
    assert _pick_urls_to_verify([tg], {}, set(), prev_bids) == ["https://h/c"]
    # a brand-new app always re-checks
    nw = {"display_bid": "com.n", "src": "wuxu", "ipa_url": "https://h/d"}
    assert _pick_urls_to_verify([nw], {}, set(), prev_bids) == ["https://h/d"]
    print("nuanced-dedup + pass-2-gate tests OK")


def test_feed_cache_and_verify_gate():
    """Feed cache round-trip and the re-verify gate: new apps and apps from
    re-downloaded feeds get verified; unchanged-feed apps are preserved."""
    import os
    from .main import (_save_feed_cache, _load_feed_cache, _needs_verify,
                      FEED_CACHE_DIR)

    # cache round-trip (uses the real .feed_cache dir, cleans up after)
    _save_feed_cache("__probe__", 123, [{"name": "x"}])
    c = _load_feed_cache("__probe__")
    assert c and c["size"] == 123 and c["data"] == [{"name": "x"}], c
    os.remove(os.path.join(FEED_CACHE_DIR, "__probe__.json"))
    assert _load_feed_cache("__probe__") is None

    changed = {"wuxu"}
    prev = {"com.y", "com.z"}
    a_new = {"display_bid": "com.x", "src": "wuxu"}
    a_old_unch = {"display_bid": "com.y", "src": "sidestore"}
    a_old_chg = {"display_bid": "com.z", "src": "accretion+wuxu"}
    assert _needs_verify(a_new, changed, prev), "new app must be verified"
    assert not _needs_verify(a_old_unch, changed, prev), "unchanged feed -> preserve"
    assert _needs_verify(a_old_chg, changed, prev), "composite src: any changed feed wins"
    print("feed-cache + verify-gate tests OK")


def test_mod_suffix_and_hack():
    """Upstream feeds append '(MOD)' to every name; it must be stripped so it
    cannot trigger the gear. hacked = a marker in the NAME or a strong
    build-modification signal in the DESCRIPTION (most feeds mark the mod
    only in the description); weak marketing words stay out."""
    from .normalize import normalize
    assert normalize({"name": "Foo Bar (MOD)"}, "x")["name"] == "Foo Bar"
    assert normalize({"name": "Foo Bar (MOD)"}, "x")["hacked"] is False, "(MOD) stripped -> no gear"
    assert normalize({"name": "Car Parking Hack (MOD)"}, "x")["hacked"] is True, "name marker"
    # description markers (the 13k+ case): "injected with premium", "premium unlocked"
    assert normalize({"name": "InShot", "localizedDescription": "injected with premium"}, "x")["hacked"] is True
    assert normalize({"name": "SolarWatch", "localizedDescription": "premium unlocked: sun times"}, "x")["hacked"] is True
    assert normalize({"name": "Regram", "localizedDescription": "cracked regram build, no ads"}, "x")["hacked"] is True
    # weak marketing words in a legit app's description must NOT trigger it
    assert normalize({"name": "Signal Secure", "localizedDescription": "premium subscription vpn"}, "x")["hacked"] is False
    assert normalize({"name": "Clean App", "description": "free premium access"}, "x")["hacked"] is False
    # nabzclan Tweaked category still marks hacked
    assert normalize({"name": "Some Tweak", "category": "Tweaked"}, "nabzclan")["hacked"] is True
    # dedup merge: a build modded by ANY feed's metadata is modded (OR)
    from .main import _nuanced_dedup
    base = {"version": "1", "developer": "", "icon_url": "", "brief": ""}
    e1 = dict(base, bundleIdentifier="com.x", name="App", ipa_url="https://h/a.ipa",
              src="accretion", size=0, hacked=False)
    e2 = dict(base, bundleIdentifier="com.x", name="App", ipa_url="", src="unkeyapp",
              size=5, hacked=True)
    out = _nuanced_dedup([e1, e2])
    assert len(out) == 1 and out[0]["hacked"] is True, "hacked OR-merged across feeds"
    print("MOD-suffix + name/description hack tests OK")


def test_head_check_headers():
    """head_check/range_check return a dict with status, size, content_type,
    updated (ISO date from Last-Modified) and etag; results are cached."""
    import os
    import urllib.error
    import scripts.head_check as hc
    from .cache import _cache_path

    class R:
        status = 200
        headers = {
            "Content-Type": "application/octet-stream",
            "Content-Length": "100",
            "Last-Modified": "Tue, 15 Dec 2026 00:33:59 GMT",
            "ETag": '"abc123"',
            "Content-Disposition": "attachment; filename=InShot_2.1.0.ipa",
        }
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    orig = hc.urllib.request.urlopen
    hc.urllib.request.urlopen = lambda *a, **k: R()
    try:
        url = "https://example.com/headers.ipa"
        p = _cache_path(url)
        if os.path.exists(p):
            os.remove(p)
        res = hc.head_check(url, retries=1)
        assert res["status"] == 200 and res["size"] == 100, res
        assert res["content_type"] == "application/octet-stream", res
        assert res["updated"] == "2026-12-15", res
        assert res["etag"] == '"abc123"', res  # ETag ships with its quotes
        # cache hit path returns the same shape
        res2 = hc.head_check(url, retries=1)
        assert res2["updated"] == "2026-12-15" and res2["etag"] == '"abc123"', res2
        if os.path.exists(p):
            os.remove(p)
        # aressign-style Range check: 206 + Content-Range, no crash
        class R260:
            status = 206
            headers = {"Content-Range": "bytes 0-0/12345", "Content-Type": "text/html"}
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
        hc.urllib.request.urlopen = lambda *a, **k: R260()
        r3 = hc.range_check("https://api.aressign.com/x")
        assert r3["status"] == 206 and r3["size"] == 12345, r3
        assert r3["content_type"] == "text/html", r3
    finally:
        hc.urllib.request.urlopen = orig
    print("head_check headers tests OK")


def test_new_flag_and_version():
    """_is_new (file released within the last 30 days) and dotted version
    from Content-Disposition filenames. ETag changes alone never mark new:
    a CDN refresh of a year-old file must not show the badge."""
    from scripts.main import _is_new, _version_from_disposition

    T = "2026-12-30"
    assert _is_new({"updated": "2026-12-20"}, T), "file date within 30 days"
    assert _is_new({"updated": "2026-11-30"}, T), "boundary: exactly 30 days"
    assert not _is_new({"updated": "2026-11-29"}, T), "31 days old -> not new"
    assert not _is_new({"updated": "2025-05-20"}, T), "the user's case: >1 year, etag changed"
    assert not _is_new({"etag": "b"}, T), "etag alone, no file date"
    assert not _is_new({"etag": "b", "updated": "2024-01-01"}, T), "etag + old date"
    assert not _is_new({}, T), "no etag, no date"

    assert _version_from_disposition("attachment; filename=InShot_2.1.0_Premium.ipa") == "2.1.0"
    assert _version_from_disposition("attachment; filename=GTA5Port.ipa") is None, "no dotted number"
    assert _version_from_disposition(None) is None
    print("new-flag + version tests OK")


def test_head_cache_policy():
    """Terminal 4xx (404) is cached for 24h; throttling (429) and 5xx are not."""
    import os
    import urllib.error
    import scripts.head_check as hc
    from .cache import _cache_path

    def make_err(code):
        return urllib.error.HTTPError("u", code, "x", None, None)

    def run_with(code):
        url = f"https://example.com/t{code}.ipa"
        p = _cache_path(url)
        if os.path.exists(p):
            os.remove(p)
        orig = hc.urllib.request.urlopen
        hc.urllib.request.urlopen = lambda *a, **k: (_ for _ in ()).throw(make_err(code))
        try:
            hc.head_check(url, retries=1)
        finally:
            hc.urllib.request.urlopen = orig
        return os.path.exists(p)

    assert run_with(404), "404 must be cached"
    assert not run_with(429), "429 (rate limit) must NOT be cached"
    assert not run_with(500), "500 must NOT be cached"
    print("head cache policy tests OK")


def main():
    # 1. Same bid + same URL from two feeds → collapse, src merges, size keeps max.
    out = _quick_dedup([_entry("com.x", "https://h/a.ipa", "a", 10),
                       _entry("com.x", "https://h/a.ipa", "b", 99)])
    assert len(out) == 1, out
    assert out[0]["src"] == "a+b", out[0]
    assert out[0]["size"] == 99, out[0]

    # 2. Same bid, different URLs (different builds/mirrors) → both survive.
    out = _quick_dedup([_entry("com.x", "https://h/a.ipa"),
                       _entry("com.x", "https://h/a_v2.ipa")])
    assert len(out) == 2, out

    # 3. Single-entry groups pass through untouched.
    e = _entry("com.x", "https://h/a.ipa")
    assert _quick_dedup([e]) == [e]

    # 4. Different bids never collapse into each other.
    out = _quick_dedup([_entry("com.x", "https://h/a.ipa"),
                       _entry("com.y", "https://h/a.ipa")])
    assert len(out) == 2, out

    # 5. Entries without a URL group together under the same bid (None == "").
    out = _quick_dedup([_entry("com.x", None, "a"), _entry("com.x", None, "b")])
    assert len(out) == 1, out

    print("dedup tests OK")
    test_normalize_bid()
    test_order_source()
    test_head_cache_policy()
    test_head_check_headers()
    test_new_flag_and_version()
    test_mod_suffix_and_hack()
    test_feed_cache_and_verify_gate()
    test_nuanced_dedup_and_pass2()


def _app(name, bid, ver):
    return {"name": name, "bundleIdentifier": bid, "version": ver, "src": "x"}


def test_order_source():
    """order_source is what LiveContainer displays: pinned -> groups -> rest."""
    from .order import order_source
    live = [
        _app("InShot", "com.ishot", "1.0.0"),
        _app("WhatsApp", "com.whatsapp.wa", "2.23.0"),
        _app("WhatsApp", "com.whatsapp.wb", "2.21.0"),
        _app("Foo", "com.foo", "1.0.0"),
    ]
    out, missing = order_source(live, ["InShot"], {"social": ["whatsapp"]})
    assert [a["bundleIdentifier"] for a in out] == [
        "com.ishot", "com.whatsapp.wa", "com.whatsapp.wb", "com.foo"], out
    assert missing == []
    # a pinned name absent from live is reported, not silently dropped
    out2, missing2 = order_source(live, ["Not There"], {})
    assert missing2 == ["Not There"], missing2
    print("order tests OK")


if __name__ == "__main__":
    main()
