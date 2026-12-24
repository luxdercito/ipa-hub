# IPA Hub — base de datos de IPAs modificadas verificadas

Base de datos auto-actualizada de apps IPAs (mods, tweaks, hacks,
premium-unlocked) con **enlaces de descarga directos verificados cada 6 h**.
Fusiona 56 feeds de la comunidad de sideloading (incluidas las librerías de
iosboom, CyPwn, WuXu, swaggyP36000, Quantum, AppTesters, SideStore y los
agregadores Accretion/R0GUEEE), el catálogo live de iosboom (aressign), un
import local manual y los canales de Telegram.

- **Web** (buscador, filtros, contadores, descarga por app): `https://luxdercito.github.io/ipa-hub/`
- **Source para LiveContainer / SideStore / AltStore / ESign / Feather**: `https://raw.githubusercontent.com/luxdercito/ipa-hub/main/source.json`
- **Repo**: `https://github.com/luxdercito/ipa-hub`

## Estado (último ciclo)

Los números cambian cada ciclo; los exactos van en `data.json.stats`.
Última regeneración (2026-12-24):

**≈ 28.900 apps live** (URL verificada 200) · ≈ 42.600 únicas en la base ·
56 feeds web + aressign + extra local + 15 canales Telegram.

## ¿De dónde se recopilan los datos?

El pipeline (`python3 -m scripts.main`) descarga y fusiona:

- **56 feeds web** definidos en `scripts/config.py` (`FEEDS`): los 5 que
  hardcodea iosboom.com en su SPA (ipaomtk, buildstore, apptesters,
  nabzclan, cypwn) + librerías de mods (wuxu, swaggy, quantum, dvntm0,
  driftywinds, spotc, youproextra…), links directos de Kamo (lite,
  flekstore, unkeyapp), agregadores (accretion, rg_merged, ripestore,
  altcomplete, omni) y sources de tools/emuladores (kb01111, burrito,
  livecont, stikdebug, utm, provenance, ish, oatmeal, manic, flycast,
  odyssey, geode, crystall1ne, retrosekai, pokemmo, mona, sidestore).
- **aressign** — catálogo live de iosboom (`api.aressign.com`, GET-only;
  sus URLs se verifican con un Range de 1 byte, no HEAD).
- **extra** — `extra_feeds.json`, import local manual de nichos estables.
- **telegram** — 15 canales vía snscrape (ver abajo).

Los feeds opcionales intermitentes (zxcvbn, swaggy-mirror, ethmods, foxster,
ucerts, minoa, melonnex, ignited, yattee, 9ani, countdown) están en la lista
`FEEDS` y se reintentan cada run; si vuelven a operar, sus apps entran solas.

**Dedup por bundleIdentifier + nombre**: dos apps con el mismo bundle id
pero nombre distinto son variantes distintas y se conservan las dos
(YouTube vs YouTubeOLED vs YouTube++). El nombre y la descripción
(`localizedDescription`) se guardan tal cual viene de cada fuente — sin
recortar ni reescribir — y las variantes comparten el **bundleIdentifier
original** (sin sufijos numéricos).

## Feeds requeridos

Si caen, el run lo avisa (el log dice `WARNING: required feed … failed`). Los 5: `ipaomtk`, `buildstore`,
`apptesters`, `nabzclan`, `cypwn`.

## Canales de Telegram

Los canales de la comunidad también reparten IPAs. Se leen vía su **vista
previa pública** (`t.me/s/<canal>`) con [snscrape](https://github.com/JustAnotherArchivist/snscrape),
sin login ni credenciales. Dos archivos:

- **`tg_feeds.json`** — la lista de canales (15) y el tope de mensajes por
  canal (`max_results`; hoy 0 = historial completo). Para añadir/quitar un
  canal se edita solo este archivo.
- **`scripts/telegram.py`** — el script que obtiene los mensajes: scrapea
  cada canal en paralelo, extrae los links de descarga **estables**
  (releases de GitHub con `.ipa`/`.tipa` resueltas vía API, y URLs directas
  de `.ipa`) y descarta los efímeros (CDN de Telegram `telesco.pe`, `tg://`,
  Mega/Drive) porque expiran y no sirven para `source.json`.

Los resultados entran al pipeline como el feed `telegram` (se procesan
**después** de los feeds de webs). Un canal sin vista pública aporta 0 y no
rompe el run; si snscrape no está instalado en el runner, el feed se
saltea con aviso.

## Qué hace cada archivo

| Archivo | Para qué |
|---|---|
| `scripts/main.py` | Orquestador del run: descarga feeds, dedup, verifica ~38.000 URLs en paralelo (HEAD) y regenera `source.json` + `data.json` |
| `scripts/config.py` | La lista de feeds (`FEEDS`), timeouts, workers, y los defaults de pinned/grupos |
| `scripts/feeds.py` | Descarga de feeds (urllib + fallback curl) y feeds especiales (aressign, local extra, delta.bz) |
| `scripts/normalize.py` | Convierte cada entrada cruda al formato canónico del pipeline |
| `scripts/dedup.py` | Dedup de duplicados exactos (mismo URL de descarga) |
| `scripts/head_check.py` | Verificación de URLs por HEAD (cacheado 24 h) y Range para aressign |
| `scripts/telegram.py` | Scrapeo de canales (snscrape) y resolución de links estables |
| `scripts/order.py` | Orden de `source.json` (pinned → grupos → el resto) |
| `scripts/cache.py` | Cache en disco de resultados HEAD (`.url_cache/`, no tracked) |
| `source.json` | Formato **AltStore v2** solo con apps **live**, ordenado — para LiveContainer/SideStore/AltStore |
| `data.json` | Inventario completo (live + dead + sin URL) — solo local, no tracked (no lo lee ningún consumer) |
| `index.html` | Web: buscador, filtros, contadores, botones de descarga y paginación |
| `extra_feeds.json` | Import manual local (apps que no están en ningún feed público) |
| `tg_feeds.json` | Lista de canales de Telegram y `max_results` por canal |
| `run_log.txt` | Log de tiempos del último run (overwrite; el workflow lo commitea) |
| `.github/workflows/update-ipas.yml` | Auto-actualización cada 6 h + manual |

`pinned.json` y `groups.json` no existen: los defaults viven en
`scripts/config.py` (`PINNED_DEFAULT`, `GROUPS_DEFAULT`). Si se crean los
archivos en la raíz del repo, el pipeline los lee y se llevan la preferencia.

## Orden de `source.json`

El orden del JSON es el orden en que las apps se ven en LiveContainer:

```
[ tus tops (PINNED_DEFAULT) ]
[ grupo social: una sola app por familia, la de mayor versión ]
[ grupo music:  idem ]
[ el resto: versión desc → bundleIdentifier → nombre ]
```

- **Tops**: los de `PINNED_DEFAULT` (hoy InShot, Messenger, Loon - KamoHack
  y juegos). Para cambiarlos, editá `PINNED_DEFAULT` en `scripts/config.py`
  o creá `pinned.json` con los nombres exactos de apps live.
- **Grupos**: cada app por familia sale **una sola vez, con su última
  versión**; la orden interna es por versión descendente. Un keyword con
  prefijo `src:` agrupa por fuente de origen (p. ej. `src:wuxu` = todas las
  apps que vienen de WuXu).
- **Delta Executor** siempre va en posición #1, con versión e IPA tomadas
  live de delta.bz.
- Para que el orden nuevo se vea: LiveContainer → tu fuente → **⋯ →
  Refresh** (o quitar y re-pegar la URL).

## Web

La web (`index.html`, en GitHub Pages) lee solo `source.json`. Los filtros se
combinan entre sí (AND): **búsqueda**, **⚙️ Mods** (solo nombres con ⚙️),
**🆕 Nuevas** (archivo publicado en los últimos 30 días, ordenado por fecha
desc), **Fuente** (un `src` compuesto `a+b` casa si contiene cualquiera de sus
tokens) y **Tamaño** (<50 / 50–200 / >200 MB). Click en una fila abre el modal
con la información completa y "Copiar enlace".

## Nombres con emojis y descripción

Cada app de `source.json` lleva su nombre real + los emojis que le aplican:

- **⚙️** — modificada/hackeada (solo si el texto de la app casa con `HACK_RE`)
- **🟢** — live (URL verificada 200 en el último ciclo)

El campo **`new`** (lo marca el pipeline y usa el filtro **🆕 Nuevas** de la
web) es `true` solo si el **archivo** se publicó dentro de los últimos 30 días:
mira la fecha `Last-Modified` del servidor (`versions[0]`). Un cambio de ETag
**no** la marca nueva — un CDN puede refrescar un archivo viejo sin que la app
sea realmente nueva.

Ejemplo: `YouTube++ ⚙️🟢` · `Minecraft 🟢`.

En la web los emojis van **luego de la versión** (`Nombre — v1.2.3 ⚙️🟢`);
en LiveContainer van al lado del nombre (la única posición que permite el
formato AltStore).

La **descripción de cada app se guarda tal cual** la publica su fuente
(`localizedDescription` verbatim → `subtitle` y `versions[0]` del
`source.json`; campo `brief` en `data.json`/web). Sin recortar, sin
reescribir.

## Cómo se actualiza sola

El workflow corre cada 6 h (y a mano: **Actions → "Update IPA list" → Run
workflow**):

1. `pip install snscrape` (para el feed de Telegram; si falla, el resto sigue).
2. **Caches** (`actions/cache`): restaura `.url_cache/` + `.feed_cache/` del
   run anterior; en un miss el pipeline re-hace todo y igual funciona.
3. `python3 -m scripts.main` — precheck (HEAD a los 56 feeds; la liveness
   reusa esos HEADs, sin segunda pasada de ping). Si cambió algo: descarga con
   firma de tamaño por feed, dedup, y verificación de ~38.000 URLs en paralelo
   en **2 oleadas** (web + telegram). El scrape de Telegram (~5 min) y la
   versión de delta.bz corren en **hilos de fondo** solapados con el pipeline,
   no lo serializan.
4. Si cambió, commitea `source.json` + `run_log.txt` (`data.json` es solo
   local y no se commitea). Message: `auto-update: refresh IPA list`.
5. **Caches** (`actions/cache`, `always()`): guarda `.url_cache/` +
   `.feed_cache/` para el próximo run.
6. GitHub Pages re-sirve la web desde `main`.

## Notas

- Los IPAs son de terceros (comunidad sideload); el repo solo indexa y
  verifica enlaces. Contenido crackeado: puede caer por DMCA; los feeds
  de origen son la vía de regeneración.
- Los feeds opcionales intermitentes fallan del lado de ellos (503/DNS); el
  script los reintenta en cada run.
- `.url_cache/` (cache HEAD de 24 h), `.feed_cache/` (feeds ya descargados,
  firmados por tamaño) y `.feed_size_cache.json` son solo locales, no
  tracked.

## Créditos

- **snscrape** ([JustAnotherArchivist/snscrape](https://github.com/JustAnotherArchivist/snscrape),
  GPL-3.0) — herramienta pública de scraping de red social; es la que hace
  posible el feed de Telegram sin credenciales. El workflow la instala de
  GitHub en cada run.
