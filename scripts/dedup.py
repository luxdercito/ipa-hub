#!/usr/bin/env python3
"""Deduplication logic for IPA Hub update script."""

def _quick_dedup(entries):
    """Deduplicate *entries* by bundleIdentifier only.
    
    Keeps one entry per unique bundleIdentifier.  This is the fast path:
    no network requests, no hash computation.  All variants sharing the
    same bundleIdentifier are collapsed into one representative entry.
    
    Returns a list with one entry per bundleIdentifier.
    """
    # Phase 1: Group by bundleIdentifier — instant, no network
    by_bid = {}
    for e in entries:
        bid = e.get("bundleIdentifier") or ""
        by_bid.setdefault(bid, []).append(e)

    # Keep the first entry per bundleIdentifier group
    deduped = []
    for bid, group in by_bid.items():
        if len(group) == 1:
            deduped.append(group[0])
            continue
        # Keep first entry; concatenate src lists if needed
        m = group[0]
        m["src"] = m.get("src", "") + "+" + "+".join(e.get("src", "") for e in group[1:] if e.get("src") and e.get("src") not in m.get("src", ""))
        deduped.append(m)

    return deduped