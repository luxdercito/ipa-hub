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

`scripts/update.py` descarga y fusiona **13 feeds** (deduplicados por
bundleIdentifier). Los feeds son fuentes públicas de la comunidad de
sideloading; los 6 primeros son exactamente los que hardcodea
iosboom.com en su SPA para alimentar su IPA Library:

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
| ucerts | `https://repo.ucerts.io/apps.json` | iOSboom / uCerts (opcional, intermitente) |
| minoa | `https://raw.githubusercontent.com/M1noa/Sideload-Tools/main/merged-apps-original-links-no-pal.json` | iOSboom / M1noa Sideload-Tools (opcional, intermitente) |

Fuentes de referencia para Kamo Hacks: su canal oficial es Telegram
(`t.me/kamohacks`, sin preview público); sus IPAs entran a esta base
vía los feeds anteriores (BuildStore, flekstore, fastsign) y vía
iappstores.com (API de descarga, sin feed JSON público hoy).

## Qué hace cada archivo

| Archivo | Para qué |
|---|---|
| `scripts/update.py` | Descarga los 13 feeds, dedup, verifica cada URL de descarga en paralelo (HEAD), y regenera `source.json` + `data.json` |
| `source.json` | Formato **AltStore v2** (apps + `versions[].downloadURL`) solo con apps **live** — para LiveContainer/SideStore/AltStore |
| `data.json` | Inventario completo (live + dead + sin URL) para la web |
| `index.html` | Web: buscador, filtros (solo live / Kamo / hackeadas), botón de descarga por app |
| `pinned.json` | Nombres de apps que **siempre** aparecen primero en `source.json` |
| `.github/workflows/update-ipas.yml` | GitHub Actions: refresco cada 6 h (cron) + manual; commitea los nuevos JSON y GitHub Pages re-sirve la web |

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

1. El workflow corre cada 6 horas: `python3 scripts/update.py`.
2. El script verifica cada URL de descarga (200 = live, 404 = dead).
3. Si algo cambió, commitea `source.json` + `data.json`.
4. GitHub Pages re-sirve la web desde `main` → la lista queda nueva.

También se puede forzar: GitHub → repo → **Actions → "Update IPA list" → Run workflow**.

## Contador y stats

`data.json.stats` trae los números que muestra la web (formato "7.000+"):
`total_unique` (apps en la base), `live` (descargables hoy),
`with_url`, `dead`, `hacked`, `kamo`, y `feeds` (apps por fuente).

## Notas

- Los IPAs son de terceros (comunidad sideload); el repo solo indexa y
  verifica enlaces. Contenido crackeado: puede caer por DMCA; los feeds de
  origen son la vía de regeneración.
- `nabzclan`, `ucerts` y `minoa` fallan intermitente (503/404 del lado de
  ellos); el script los reintenta en cada run.
