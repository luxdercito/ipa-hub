#!/usr/bin/env python3
"""Configuration constants for IPA Hub update script."""

# Cache directory
CACHE_DIR = ".url_cache"

# HTTP timeouts
HEAD_TIMEOUT = 8  # seconds per HEAD request

# Worker counts (balanced for performance vs rate-limiting)
MAX_WORKERS_DOWNLOAD = 20  # feeds download
MAX_WORKERS_VERIFY = 32  # URL verification

# Cache TTL in seconds (24 hours)
CACHE_TTL = 86400

# iosboom live catalog (aressign API) — public, no auth, but GET-only (no HEAD)
ARESIGN_CATALOG_URL = "https://api.aressign.com/v1/brand-library/catalog?brand=iosboom&v=6"
ARESIGN_DL_PREFIX = "https://api.aressign.com/v1/brand-library/download/"

# Feed definitions: (name, url, kind, required)
FEEDS = [
    # required (iosboom default feeds)
    ("ipaomtk", "https://raw.githubusercontent.com/drphe/KhoIPA/main/upload/ipaomtk.json", "dict.apps", True),
    ("buildstore", "https://raw.githubusercontent.com/drphe/KhoIPA/refs/heads/main/upload/repo.buildstore.json", "dict.apps", True),
    ("apptesters", "https://repository.apptesters.org/apps.json", "dict.apps", True),
    ("nabzclan", "https://appstore.nabzclan.vip/repos/scarlet.php", "dict.categories", True),
    # cypwn — big modded-IPA library
    ("cypwn", "https://ipa.cypwn.xyz/cypwn.json", "dict.apps", True),
    # external IPA libraries — optional
    ("wuxu", "https://wuxu1.github.io/wuxu-complete-plus.json", "dict.apps", False),
    ("swaggy", "https://raw.githubusercontent.com/swaggyP36000/TrollStore-IPAs/main/apps_esign.json", "dict.apps", False),
    ("quantum", "https://quarksources.github.io/dist/quantumsource.min.json", "dict.apps", False),
    ("quantum2", "https://quarksources.github.io/dist/quantumsource%2B%2B.min.json", "dict.apps", False),
    ("sidestore", "https://community-apps.sidestore.io/sidecommunity.json", "dict.apps", False),
    # Kamo direct-link feeds
    ("lite", "https://raw.githubusercontent.com/drphe/KhoIPA/main/upload/repo.lite.json", "dict.apps", False),
    ("flekstore", "https://raw.githubusercontent.com/drphe/KhoIPA/main/upload/repo.flekstore.json", "dict.apps", False),
    ("unkeyapp", "https://raw.githubusercontent.com/drphe/KhoIPA/main/upload/repo.unkeyapp.json", "dict.apps", False),
    # more optional libraries
    ("wuxu2", "https://wuxu1.github.io/wuxu-complete.json", "dict.apps", False),
    ("dvntm0", "https://raw.githubusercontent.com/dvntm0/AltStore/refs/heads/main/repo.json", "dict.apps", False),
    ("driftywinds", "https://driftywinds.github.io/AltStore/apps.json", "dict.apps", False),
    ("spotc", "https://spotc-repo.yodaluca.dev/AltStore%20Repo.json", "dict.apps", False),
    ("livecont", "https://github.com/LiveContainer/LiveContainer/releases/download/nightly/apps_nightly.json", "dict.apps", False),
    ("stikdebug", "https://stikdebug.xyz/index.json", "dict.apps", False),
    ("utm", "https://alt.getutm.app", "dict.apps", False),
    ("provenance", "https://provenance-emu.com/apps.json", "dict.apps", False),
    # YouProEXTRA / RipeStore / AltStore-Complete
    ("youproextra", "https://raw.githubusercontent.com/mrdrvt99/Altstore-Repository/main/apps.json", "dict.apps", False),
    ("ripestore", "https://github.com/RipeStore/repos/raw/refs/heads/main/RipeStore.json", "dict.apps", False),
    ("altcomplete", "https://raw.githubusercontent.com/QuarkSources/quarksources.github.io/main/altstore-complete.json", "dict.apps", False),
    # mega-aggregators
    ("accretion", "https://getaccretion.github.io/source.json", "dict.apps", False),
    ("rg_merged", "https://raw.githubusercontent.com/R0GUEEE/sidestore-sources/main/sources/merged.json", "dict.apps", False),
    # official / tool & emulator sources
    ("omni", "https://raw.githubusercontent.com/Omni-Development/The-Omni-Repository/refs/heads/main/app-repo.json", "dict.apps", False),
    ("kb01111", "https://kb01111.github.io/Sideload-Sources/source.json", "dict.apps", False),
    ("burrito", "https://burritosoftware.github.io/altstore/channels/burritosource.json", "dict.apps", False),
    ("ish", "https://ish.app/altstore.json", "dict.apps", False),
    ("oatmeal", "https://altstore.oatmealdome.me", "dict.apps", False),
    ("manic", "https://apps.manicemu.site/altstore", "dict.apps", False),
    ("flycast", "https://github.com/chachillie/Flycast-iOS/raw/refs/heads/main/flycast-ios.json", "dict.apps", False),
    ("odyssey", "https://theodyssey.dev/altstore/odysseysource.json", "dict.apps", False),
    ("geode", "https://ios-repo.geode-sdk.org/altsource/main.json", "dict.apps", False),
    ("crystall1ne", "https://alt.crystall1ne.dev", "dict.apps", False),
    ("retrosekai", "https://repo.untitledcharts.com", "dict.apps", False),
    ("pokemmo", "https://pokemmo.eu/altstore/", "dict.apps", False),
    ("mona", "https://raw.githubusercontent.com/delia-cheminot/mona-hrt/refs/heads/main/ios_source.json", "dict.apps", False),
    # optional (dead today, but retried every run)
    ("zxcvbn", "https://aio.zxcvbn.fyi/r/repo.altstore.json", "dict.apps", False),
    ("swaggy_mirror", "https://swaggy.grr.ovh/repo.json", "dict.apps", False),
    ("ethmods", "https://repo.ethsign.fyi", "dict.apps", False),
    ("foxster", "https://therealfoxster.github.io/altsource-v1/", "dict.apps", False),
    ("ucerts", "https://repo.ucerts.io/apps.json", "dict.apps", False),
    ("minoa", "https://raw.githubusercontent.com/M1noa/Sideload-Tools/main/merged-apps-original-links-no-pal.json", "dict.apps", False),
    ("melonnex", "https://git.ryujinx.app/melonx/emu/-/raw/XC-ios-ht/source.json", "dict.apps", False),
    ("ignited", "https://altstore.ignitedemulator.com/", "dict.apps", False),
    ("yattee", "https://repos.yattee.stream/alt/apps.json", "dict.apps", False),
    ("9ani", "https://9ani.app/api/altstore", "dict.apps", False),
    ("countdown", "https://neoarz.github.io/Countdown-App/Countdown.json", "dict.apps", False),
    # drphe/KhoIPA extra uploads (probed live: ~4.2k new apps vs source.json)
    ("ipaomtkg", "https://raw.githubusercontent.com/drphe/KhoIPA/main/upload/ipaomtkg.json", "dict.apps", False),
    ("tiptip", "https://raw.githubusercontent.com/drphe/KhoIPA/main/upload/tiptip.json", "dict.apps", False),
    ("favorite", "https://raw.githubusercontent.com/drphe/KhoIPA/main/upload/repo.favorite.json", "dict.apps", False),
    ("game", "https://raw.githubusercontent.com/drphe/KhoIPA/main/upload/game.json", "dict.apps", False),
    ("epic", "https://raw.githubusercontent.com/drphe/KhoIPA/main/upload/EpicGamesIPASource.json", "dict.apps", False),
    # riftys repo (notrifty1) — ketchapp / bearbit / truecaller niches
    ("rifty", "https://raw.githubusercontent.com/notrifty1/riftysrepo/refs/heads/main/reposource.json", "dict.apps", False),
]

# Pinned apps default
PINNED_DEFAULT = [
    "GTA V Port", "Geometry Dash", "Hill Climb 2", "Standoff 2", "9Kings",
    "InShot", "Car Parking Hack", "Pokemon Cafe Hack", "Royal Match Hack",
    "Candy Crush Saga", "Clash of Clan", "Subway Surfers City", "Trophy Hunter",
    "DUST: Dirt ATV Offroad Racing", "Gridpunk", "Battleheart 2", "Messenger",
    "Superstore Story 3D", "Rising Racer", "Loon - KamoHack", "Township Hack",
]

# Featured groups default
GROUPS_DEFAULT = {
    "social": ["facebook", "instagram", "tiktok", "messenger", "whatsapp", "snapchat",
               "discord", "telegram", "twitter", "reddit", "threads", "pinterest",
               "signal secure", "weibo", "微博"],
    "music": ["spotify", "soundcloud", "youtube music", "metrolist", "tidal",
              "amazon music"],
}

# Hack regex (name)
import re
HACK_RE = re.compile(
    r"\b(crack(?:ed)?|mod(?:d)?|hack(?:ed|s)?|tweak(?:ed|s)?|unlock(?:ed)?|"
    r"disable(?:d)?|no\s*ads?|ad\s*free|adfree|subscription unlocked|free\s+premium|"
    r"vip|god\s+mode|auto\s+win|cheat|infinite|unlimited|lifetime|"
    r"jailbreak|free\s+in-app purchases|bypass)\b",
    re.I,
)
# Hack regex (description): most feeds mark the mod in the description, not
# the name ("injected with premium", "premium unlocked", "no ads"). Strong
# build-modification signals only — a lone "premium"/"vip" stays out: a
# legit app's own description says "premium subscription" and that is not a mod.
HACK_DESC_RE = re.compile(
    r"\b(crack(?:ed)?|hack(?:ed|s)?|mod(?:s|ded)?|tweak(?:s|ed)?|inject(?:ed)?|"
    r"unlock(?:s|ed)?|bypass(?:es|ed)?|cheat(?:s|ing)?|jailbreak|"
    r"infinite|unlimited|lifetime|god\s*mode|auto\s*win|"
    r"no[\s-]*ads?|ad[\s-]*free|adfree|paid\s*(?:games?|apps?|features?|content)|"
    r"free\s*(?:version|in-app purchases))\b",
    re.I,
)

# NABZCLAN categories
NABZCLAN_CATEGORIES = ["Tweaked", "Utilities", "Games", "Newly Added"]

UA = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15"}