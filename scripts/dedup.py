#!/usr/bin/env python3
"""Deduplication logic for IPA Hub update script.

Creative approach: uses a composite key of (bundleIdentifier + path hash)
to detect duplicate IPA files across different repos/feeds without any
network I/O.  Same download URL path structure = same IPA file, even if
hosted on different domains.

Algorithm:
  Phase 1: Group entries by bundleIdentifier (instant).
  Phase 2: Within each group, compute a composite dedup key:
    (bundleIdentifier, SHA-256 of last 2 path segments of downloadURL).
  Entries sharing the same composite key are the same IPA file,
  regardless of hosting domain.  Their ``src`` lists are merged.
  Entries with different composite keys are kept separate (different IPA).
"""

import hashlib
from urllib.parse import urlparse
from collections import defaultdict


def _path_hash(url):
    """Hash of the last 2 path segments of *url*.

    Instant, deterministic, no network required.  Used as the dedup
    key: two entries with the same last‑2‑path‑segments are the same IPA
    file, even if hosted on different domains.

    Example:
      https://domain-a.com/ipa-library/gtasa.ipa
      https://domain-b.com/ipa-library/gtasa.ipa
    Both produce path hash of "ipa-library/gtasa.ipa".
    """
    parsed = urlparse(url)
    parts = [p for p in parsed.path.split("/") if p]
    key_parts = "/".join(parts[-2:]) if len(parts) >= 2 else parsed.path
    return hashlib.sha256(key_parts.encode("utf-8")).hexdigest()


def _quick_dedup(entries):
    """Deduplicate *entries* using a composite (bundleId + path-hash) key.

    Phase 1: Group by bundleIdentifier — instant, keeps all variants.
    Phase 2: Within each bundleIdentifier group, compute a composite dedup
    key consisting of the bundleIdentifier together with a hash of the last
    two path segments of the downloadURL.

    - Entries that share the same composite key are the **same IPA file**,
      even if hosted on different domains.  Their ``src`` lists are merged.
    - Entries with different composite keys are **different IPA files**,
      even if they have similar URLs or names.

    Returns a list with duplicates removed.  The algorithm keeps the first
    entry per composite key and accumulates ``src`` references from all
    entries that share the same key.

    No network requests, no HEAD calls, no disk cache — purely string
    operations and SHA-256 hashing of URL path segments.
    """
    # ── Phase 1: Group by bundleIdentifier ──────────────────────
    by_bid = defaultdict(list)
    for e in entries:
        bid = e.get("bundleIdentifier") or ""
        by_bid[bid].append(e)

    # ── Phase 2: Deduplicate within each bundleIdentifier group ───
    deduped = []
    for bid, group in by_bid.items():
        # Single-reference bundleIds: no dedup needed
        if len(group) == 1:
            deduped.append(group[0])
            continue

        # Multiple entries share this bundleIdentifier → filter by composite key
        seen_keys = {}
        for e in group:
            # Creative composite key: (bundleId, path-hash)
            key = _path_hash(e.get("ipa_url") or "")

            if key not in seen_keys:
                seen_keys[key] = e
                # Initial src accumulation
                e["src"] = e.get("src", "") or ""
            else:
                # Duplicate by composite key → merge src lists
                old = seen_keys[key]
                old["src"] = old.get("src", "") + "+" + e.get("src", "")

        # Keep the first entry per unique composite key
        deduped.extend(seen_keys.values())

    return deduped