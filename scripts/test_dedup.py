#!/usr/bin/env python3
"""Plain-assert tests for _quick_dedup. Run: python3 -m scripts.test_dedup"""

from .dedup import _quick_dedup


def _entry(bid, url, src="a", size=0):
    return {"bundleIdentifier": bid, "ipa_url": url, "src": src, "size": size}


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


if __name__ == "__main__":
    main()
