#!/usr/bin/env python3
"""Ordering and configuration loading for IPA Hub update script."""

import json

from .config import (
    PINNED_DEFAULT, GROUPS_DEFAULT, HACK_RE
)
from .normalize import _app_family, _ver_parts, _ver_key, group_family


def order_source(live, pinned_names, groups):
    """Order apps for ``source.json``.
    
    Order is:
      1. Pinned apps (from *pinned_names*, in the given order).
      2. One app per featured group (newest release per app family, newest on
         top).  A family claimed by an earlier group never repeats in a later
         one.
      3. Everything else, sorted by (bundleIdentifier, name.lower‑case, version
         descending).
    """
    by_name = {}
    for a in live:
        by_name.setdefault((a.get("name") or "").strip().lower(), a)

    pinned, placed_ids, missing = [], set(), []

    # --- pinned apps ---
    for p in pinned_names:
        key = p.strip().lower()
        a = by_name.get(key)
        if a and a["bundleIdentifier"] not in placed_ids:
            pinned.append(a)
            placed_ids.add(a["bundleIdentifier"])
        else:
            missing.append(p)

    # --- featured groups ---
    groups_out = []
    placed_fams = set()
    for gname, keywords in groups.items():
        best = {}
        for a in live:
            if a["bundleIdentifier"] in placed_ids:
                continue
            if group_family(a, keywords) is None:
                continue
            fam = _app_family(a)
            if not fam or fam in placed_fams:
                continue
            prev = best.get(fam)
            if prev is None or _ver_key(a) > _ver_key(prev):
                best[fam] = a
        fams = sorted(best.items(), key=lambda kv: (_ver_key(kv[1]), kv[0]), reverse=True)
        groups_out.extend(app for _, app in fams)
        for fam, app in fams:
            placed_fams.add(fam)
            placed_ids.add(app["bundleIdentifier"])
        print(f"group {gname}: {len(fams)} apps")

    # --- rest of apps ---
    rest = [a for a in live if a["bundleIdentifier"] not in placed_ids]
    rest.sort(key=lambda a: (a["bundleIdentifier"], (a.get("name") or "").lower()))
    rest.sort(key=_ver_key, reverse=True)
    return pinned + groups_out + rest, missing


def load_pinned():
    """Return the list of pinned app names.

    Reads ``pinned.json`` if it exists and is a valid list of strings;
    otherwise returns ``PINNED_DEFAULT``.
    """
    try:
        with open("pinned.json") as f:
            names = json.load(f)
            if isinstance(names, list) and all(isinstance(x, str) for x in names):
                return names
        print("pinned.json is not a list of names; using defaults")
    except FileNotFoundError:
        return PINNED_DEFAULT
    except Exception as e:
        print(f"pinned.json invalid ({e}); using defaults")
    return PINNED_DEFAULT


def load_groups():
    """Return the dict of featured groups.

    Reads ``groups.json`` if it exists and is a valid dict of keyword lists;
    otherwise returns ``GROUPS_DEFAULT``.
    """
    try:
        with open("groups.json") as f:
            data = json.load(f)
        ok = (isinstance(data, dict)
              and all(isinstance(v, list) and all(isinstance(k, str) for k in v)
                      for v in data.values())
              if data else False)
        if ok:
            return data
        print("groups.json is not a dict of keyword lists; using defaults")
    except FileNotFoundError:
        return GROUPS_DEFAULT
    except Exception as e:
        print(f"groups.json invalid ({e}); using defaults")
    return GROUPS_DEFAULT