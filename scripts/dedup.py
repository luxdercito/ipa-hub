#!/usr/bin/env python3
"""Deduplication logic for IPA Hub update script.

Quick dedup collapses only EXACT duplicates: the same download URL repeated
across feeds.  Different URLs of the same app (different builds, mirrors or
re-signed IPAs) are all kept so multiple versions stay available.
"""

from collections import defaultdict


def _quick_dedup(entries):
    """Deduplicate entries by full (bundleIdentifier, download URL) key.

    Phase 1: Group by bundleIdentifier — instant, no I/O.
    Phase 2: Within each group, entries whose FULL download URL was already
    seen are dropped and their ``src`` attribution merged into the kept
    entry.  Groups with a single entry skip Phase 2 entirely.
    """
    by_bid = defaultdict(list)
    for e in entries:
        by_bid[e.get("bundleIdentifier") or ""].append(e)

    deduped = []
    for group in by_bid.values():
        if len(group) == 1:
            deduped.append(group[0])
            continue

        # dict key = full URL: duplicates collapse, different builds survive
        by_url = {}
        for e in group:
            prev = by_url.get(e.get("ipa_url") or "")
            if prev is None:
                by_url[e.get("ipa_url") or ""] = e
            else:
                prev["src"] = prev.get("src", "") + "+" + e.get("src", "")
                prev["size"] = max(prev.get("size") or 0, e.get("size") or 0)
                # a build modded by any feed's metadata is modded
                prev["hacked"] = bool(prev.get("hacked")) or bool(e.get("hacked"))
        deduped.extend(by_url.values())

    return deduped