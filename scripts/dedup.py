#!/usr/bin/env python3
"""Deduplication logic for IPA Hub update script."""

from .cache import _read_cache, _write_cache, CACHE_TTL


def _first_bytes_hash_cached(url, n=256):
    """Return the SHA-256 hash of the first *n* bytes fetched from *url*.

    Uses the disk cache (with TTL) so repeated calls for the same URL within
    24 h do not re-download the data.
    """
    cached = _read_cache(url)
    if cached is not None and cached.get("first_bytes_hash") is not None:
        return cached["first_bytes_hash"]
    import hashlib
    import urllib.request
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
    """Deduplicate *entries* by bundleIdentifier first, then by first-bytes hash.

    Phase 1: Group by bundleIdentifier — instant, keeps all variants.
    Phase 2: Within each bundleIdentifier group, use first-bytes hash to
    eliminate exact duplicates (same IPA file under different names).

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