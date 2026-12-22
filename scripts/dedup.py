#!/usr/bin/env python3
"""Deduplication logic for IPA Hub update script.

Uses downloadURL hash as the dedup key (instant, no network).
Within same bundleIdentifier groups, checks if downloadURL hashes match
to eliminate exact duplicates. Skips bundle IDs with only 1 entry.
"""

import hashlib


def _url_hash(url):
    """Compute SHA-256 hex digest of a URL string.

    Instant, deterministic, no network required.  Used as the dedup key:
    if two entries have the same downloadURL they are the same IPA file.
    """
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


def _quick_dedup(entries):
    """Deduplicate *entries* by downloadURL hash, grouped by bundleIdentifier.

    Phase 1: Group by bundleIdentifier — instant, keeps all variants.
    Phase 2: Within each group, use downloadURL hash to eliminate exact
    duplicates (same IPA file under different names or from different repos).

    Entries that share the same bundleIdentifier but have different
    downloadURL hashes are kept separate (different IPA content).

    Returns a list with duplicates removed.  The algorithm:

    1. Skips groups where the bundleIdentifier appears only once
       (no dedup needed — already unique).
    2. For groups with multiple entries, computes the URL hash for each
       entry and keeps only the first entry per unique hash.
    3. Concatenates ``src`` lists for entries that share the same hash,
       so all mirrors of the same IPA are attributed to the kept entry.
    """
    # ── Phase 1: Group by bundleIdentifier ──────────────────────
    by_bid = {}
    for e in entries:
        bid = e.get("bundleIdentifier") or ""
        by_bid.setdefault(bid, []).append(e)

    # ── Phase 2: Deduplicate within each group ──────────────────
    deduped = []
    for bid, group in by_bid.items():
        # If the bundleIdentifier is referenced only once, no dedup needed
        if len(group) == 1:
            deduped.append(group[0])
            continue

        # Multiple entries share this bundleIdentifier → filter by URL hash
        seen_hashes = {}
        for e in group:
            url = e.get("ipa_url") or ""
            h = _url_hash(url)  # instant, deterministic, no network

            if h not in seen_hashes:
                seen_hashes[h] = e
                # Accumulate source references
                e["src"] = e.get("src", "") or ""
            else:
                # Duplicate by URL hash — merge src
                old = seen_hashes[h]
                old["src"] = old.get("src", "") + "+" + e.get("src", "")

        # Keep the first entry per unique URL hash
        deduped.extend(seen_hashes.values())

    return deduped