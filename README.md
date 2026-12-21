# IPA Hub — base de datos de IPAs hackeadas verificadas

Base de datos auto-actualizada de apps IPAs modificadas (mods, hacks,
tweaks, premium-unlocked) con **enlaces de descarga directos verificados**.
La página web lista todo con búsqueda y descarga individual; el
`source.json` se usa en LiveContainer / SideStore / AltStore / ESign / Feather.

- Web: `https://luxdercito.github.io/ipa-hub/`
- Source LiveContainer/SideStore: `https://luxdercito.github.io/ipa-hub/source.json`
- Source (raw): `https://raw.githubusercontent.com/luxdercito/ipa-hub/main/source.json`
- Repo: `https://github.com/luxdercito/ipa-hub`

## ¿De dónde se recopilan los datos?

`scripts/update.py` descarga y fusiona **50 feeds**. Los feeds son fuentes
públicas de la comunidad de sideloading; los primeros son exactamente los
que hardcodea iosboom.com en su SPA para alimentar su IPA Library.

Dedupe por **bundleIdentifier + nombre**: dos apps con el mismo bundle id
pero distinto nombre son **variantes distintas** y se conservan las dos
(YouTube vs YouTubeOLED vs YouTube++, Facebook vs Facebook++ vs
FacebookNoAds, SoundCloud vs SoundCloud++…). El nombre se guarda **tal cual
viene en el feed** (identifica si la app es hackeada, tweakeada, no-ads,
premium, etc.), y a cada variante se le asigna un `bundleIdentifier`
mostrable único (`.2`, `.3`…) para que LiveContainer la liste por separado.

| Feed | URL de origen | Tipo |
|---|---|---|
| ipaomtk | `https://raw.githubusercontent.com/drphe/KhoIPA/main/upload/ipaomtk.json` | iOSboom (IPAOMTK) |
| buildstore | `https://raw.githubusercontent.com/drphe/KhoIPA/refs/heads/main/upload/repo.buildstore.json` | iOSboom (BuildStore, apps de KAMO HACkS) |
| apptesters | `https://repository.apptesters.org/apps.json` | iOSboom / AppTesters.org (~11k apps, GitHub releases) |
| nabzclan | `https://appstore.nabzclan.vip/repos/scarlet.php` | iOSboom / NabzClan (categoría "Tweaked" = hackeadas) |
| cypwn | `https://ipa.cypwn.xyz/cypwn.json` | CyPwn IPA Library |
| wuxu | `https://wuxu1.github.io/wuxu-complete-plus.json` | WuXu's Library |
| swaggy | `https://raw.githubusercontent.com/swaggyP36000/TrollStore-IPAs/main/apps_esign.json` | swaggyP36000 TrollStore-IPAs |
| quantum | `https://quarksources.github.io/dist/quantumsource.min.json` | Quantum Source |
| quantum2 | `https://quarksources.github.io/dist/quantumsource%2B%2B.min.json` | Quantum Source++ |
| sidestore | `https://community-apps.sidestore.io/sidecommunity.json` | SideStore Team Picks |
| lite / flekstore / unkeyapp | `https://raw.githubusercontent.com/drphe/KhoIPA/main/upload/repo.{lite,flekstore,unkeyapp}.json` | Enlaces directos de Kamo Hacks (fastsign.dev, s3-storage.flekstore.com, cdn.unkeyapp.com) |
| wuxu2 | `https://wuxu1.github.io/wuxu-complete.json` | WuXu's Library (edición completa: apps + emuladores + tweaks) |
| dvntm0 | `https://raw.githubusercontent.com/dvntm0/AltStore/refs/heads/main/repo.json` | dvntm0 Repo (mods de YouTube, Spotify, redes) |
| driftywinds | `https://driftywinds.github.io/AltStore/apps.json` | DriftyWinds (utilidades y tweaks variados) |
| spotc | `https://spotc-repo.yodaluca.dev/AltStore%20Repo.json` | SpotC (mods de Spotify) |
| livecont | `https://github.com/LiveContainer/LiveContainer/releases/download/nightly/apps_nightly.json` | LiveContainer (builds estables y nocturnas) |
| stikdebug | `https://stikdebug.xyz/index.json` | StikDebug (JIT on-device) |
| utm | `https://alt.getutm.app` | UTM (máquinas virtuales) |
| provenance | `https://provenance-emu.com/apps.json` | Provenance (emulador multi-consola) |
| youproextra | `https://raw.githubusercontent.com/mrdrvt99/Altstore-Repository/main/apps.json` | YouProEXTRA (YTLite, YTMusicUltimate y otros YouTube/YouTube Music mods) |
| ripestore | `https://github.com/RipeStore/repos/raw/refs/heads/main/RipeStore.json` | RipeStore (espejos consolidados sincronizados por Actions) |
| altcomplete | `https://raw.githubusercontent.com/QuarkSources/quarksources.github.io/main/altstore-complete.json` | AltStore Complete (QuarkSources: mods + streaming + utilidades) |
| accretion | `https://getaccretion.github.io/source.json` | Accretion (agregador: funde 161 fuentes públicas, ~5.200 apps únicas) |
| rg_merged | `https://raw.githubusercontent.com/R0GUEEE/sidestore-sources/main/sources/merged.json` | R0GUEEE sidestore-sources (agregador: fastsign/dsewerek/ittza7aa/neoncat/etc., ~9.500 apps) |
| omni | `https://raw.githubusercontent.com/Omni-Development/The-Omni-Repository/refs/heads/main/app-repo.json` | The Omni Repository |
| kb01111 | `https://kb01111.github.io/Sideload-Sources/source.json` | KB01111 Sideload-Sources (48 tools/emuladores, actualizado cada 6 h, links a releases de GitHub) |
| burrito | `https://burritosoftware.github.io/altstore/channels/burritosource.json` | Burrito's AltStore |
| ish | `https://ish.app/altstore.json` | iSH (shell Linux on iOS) |
| oatmeal | `https://altstore.oatmealdome.me` | OatmealDome / DolphiniOS (GameCube/Wii) |
| manic | `https://apps.manicemu.site/altstore` | Manic EMU (multi-consola) |
| flycast | `https://github.com/chachillie/Flycast-iOS/raw/refs/heads/main/flycast-ios.json` | Flycast iOS (Dreamcast) |
| odyssey | `https://theodyssey.dev/altstore/odysseysource.json` | Odyssey / Taurine (jailbreak) |
| geode | `https://ios-repo.geode-sdk.org/altsource/main.json` | Geode (mod loader de Geometry Dash) |
| crystall1ne | `https://alt.crystall1ne.dev` | Crystall1ne (PojavLauncher y utilidades) |
| retrosekai | `https://repo.untitledcharts.com` | RetroSekai (emulador) |
| pokemmo | `https://pokemmo.eu/altstore/` | PokéMMO (juego MMO) |
| mona | `https://raw.githubusercontent.com/delia-cheminot/mona-hrt/refs/heads/main/ios_source.json` | Mona |
| zxcvbn / swaggy-mirror / ethmods / foxster | `aio.zxcvbn.fyi` · `swaggy.grr.ovh` · `repo.ethsign.fyi` · `therealfoxster.github.io` | Fuentes originales de mods (caídas hoy; opcionales, se reintentan cada run) |
| ucerts | `https://repo.ucerts.io/apps.json` | iOSboom / uCerts (opcional, intermitente) |
| minoa | `https://raw.githubusercontent.com/M1noa/Sideload-Tools/main/merged-apps-original-links-no-pal.json` | iOSboom / M1noa Sideload-Tools (opcional, intermitente) |
| melonnex / ignited / yattee / 9ani / countdown | URLs en `scripts/update.py` | Emuladores/clientes (caídos hoy; opcionales, se reintentan cada run) |

Fuentes de referencia para Kamo Hacks: su canal oficial es Telegram
(`t.me/kamohacks`, sin preview público); sus IPAs entran a esta base
vía los feeds anteriores (BuildStore, flekstore, fastsign) y vía
iappstores.com (API de descarga, sin feed JSON público hoy).

## Qué hace cada archivo

| Archivo | Para qué |
|---|---|
| `scripts/update.py` | Descarga los 50 feeds, dedup por bid+nombre (variantes separadas), verifica cada URL en paralelo (HEAD), y regenera `source.json` + `data.json` |
| `source.json` | Formato **AltStore v2** (apps + `versions[].downloadURL` + `subtitle`/`localizedDescription`) solo con apps **live** — para LiveContainer/SideStore/AltStore |
| `data.json` | Inventario completo (live + dead + sin URL) para la web, con `brief` (descripción) por app |
| `index.html` | Web: buscador, filtros (solo live / Kamo / hackeadas), descripción breve y botón de descarga por app |
| `pinned.json` | Nombres de apps que **siempre** aparecen primero en `source.json` |
| `.github/workflows/update-ipas.yml` | **Subido y corriendo** — refresco cada 6 h (cron) + manual (Actions → "Update IPA list"); commitea los JSON y Pages re-sirve la web |

## Orden dentro de `source.json`

El orden del JSON es el orden en que las apps se ven en LiveContainer:

1. **Apps fijas (tops)** — las que estén en `pinned.json` van SIEMPRE al
   inicio, en el orden del archivo. Si un nombre ya no existe en el set
   live, se salta y el script lo avisa. Para cambiarlas, editá `pinned.json`
   (lista de nombres exactos de apps) y commiteá.
2. **El resto** ordenado por: **versión descendente** (la última versión de
   cada app siempre queda arriba), luego **bundleIdentifier** y por último
   **nombre**.

```
[
  <pinned 1>, <pinned 2>, ...,            # fijas del pinned.json
  <app v9.1>, <app v9.0>, <app v8.2>, ... # versión desc → bundleId → nombre
]
```

> Para LiveContainer, refrescá la fuente cuando cambie el `source.json`
> (botón de 3 puntos → refresh) para ver el orden nuevo.

## Cómo se actualiza sola

El workflow ya está subido y corriendo (`c9aff05` fue el primer
auto-update). El ciclo:

1. El workflow corre cada 6 horas: `python3 scripts/update.py`.
2. El script verifica cada URL de descarga (200 = live, 404 = dead).
3. Si algo cambió, commitea `source.json` + `data.json`.
4. GitHub Pages re-sirve la web desde `main` → la lista queda nueva.

También se puede forzar: GitHub → repo → **Actions → "Update IPA list" → Run workflow**.

## Contador y stats

`data.json.stats` trae los números que muestra la web (formato "7.000+"):
`total_unique` (apps en la base), `live` (descargables hoy),
`with_url`, `dead`, `hacked`, `kamo`, y `feeds` (apps por fuente).

Última regeneración (estado real): **24.139 apps únicas** | **12.124 live**
| 20.149 con URL directa | 7.460 dead | 8.032 hackeadas | 263 de Kamo.

## Nombres con emojis, descripción breve y variantes

Cada app de `source.json` lleva su nombre real seguido de los emojis que le
aplican:

- **⚙️** — app modificada/hackeada (mod, tweak, crack, premium)
- **🟢** — live: la URL de descarga respondió 200 en la última verificación

Ejemplo: `YouTube++ ⚙️🟢` · `Messenger ⚙️🟢` · `Minecraft 🟢`.

En la web los emojis van **luego de la versión** (`Nombre — v1.2.3 ⚙️🟢`),
no pegados al nombre; en LiveContainer/SideStore van al lado del nombre
(única posición que el formato AltStore permite).

La descripción corta de qué hace el mod (tomada tal cual del feed) va en
el `subtitle` y en `versions[0].localizedDescription` de `source.json`, y
como `brief` en `data.json` / la web.

Los nombres se conservan **verbatim** desde el feed (Facebook++, YouTube++,
YouTubeOLED, SoundCloud AdFree, Wolf for Facebook…) para que la lista
identifique qué variante es. El orden respeta `pinned.json` → grupos de
`groups.json` (social, music, wuxu) → sort por versión desc → bundleId →
nombre.

## Notas

- Los IPAs son de terceros (comunidad sideload); el repo solo indexa y
  verifica enlaces. Contenido crackeado: puede caer por DMCA; los feeds de
  origen son la vía de regeneración.
- `nabzclan`, `ucerts` y `minoa` fallan intermitente (503/404 del lado de
  ellos); el script los reintenta en cada run.
