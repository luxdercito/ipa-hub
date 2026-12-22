#!/usr/bin/env python3
"""Grouping logic for IPA Hub update script."""

import json

from .config import GROUPS_DEFAULT, HACK_RE


def group_family(a, keywords):
    """Return the first keyword (from *keywords*) that matches *a*.
    
    ``src:``‑prefixed keywords are matched against the app's source feed name.
    Ordinary keywords are matched (case‑insensitive) against the concatenated
    app name + bundle identifier.
    """
    blob = f"{a.get('name') or ''} {a.get('bundleIdentifier') or ''}".lower()
    for kw in keywords:
        kw = str(kw).lower()
        if kw.startswith("src:"):
            if kw[4:] in (a.get("src") or ""):
                return kw
        elif kw in blob:
            return kw
    return None


def load_groups():
    """Load groups from groups.json or return defaults."""
    import os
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


def load_pinned():
    """Load pinned apps from pinned.json or return defaults."""
    import os
    try:
        with open("pinned.json") as f:
            names = json.load(f)
            if isinstance(names, list) and all(isinstance(x, str) for x in names):
                return names
        print("pinned.json is not a list of names; using defaults")
    except FileNotFoundError:
        from .config import PINNED_DEFAULT
        return PINNED_DEFAULT
    except Exception as e:
        print(f"pinned.json invalid ({e}); using defaults")
    return PINNED_DEFAULT