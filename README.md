# IPA Hub — base de datos de IPAs modificadas verificadas

Base de datos auto-actualizada de apps IPAs (mods, tweaks, hacks,
premium-unlocked) con **enlaces de descarga directos verificados cada 6 h**.
Fusiona 50 fuentes de la comunidad de sideloading (incluidas las librerías
de iosboom, CyPwn, WuXu, swaggyP36000, Quantum, AppTesters, SideStore y los
agregadores Accretion/R0GUEEE).

- **Web** (buscador, filtros, contadores, descarga por app): `https://luxdercito.github.io/ipa-hub/`
- **Source para LiveContainer / SideStore / AltStore / ESign / Feather**: `https://raw.githubusercontent.com/luxdercito/ipa-hub/main/source.json`
- **Repo**: `https://github.com/luxdercito/ipa-hub`

## Estado (última regeneración)

**≈ 11296 apps live** (URL verificada 200) · ≈ 24.000 únicas en la base ·
≈ 8.000 hackeadas · 50 feeds activos + 9 opcionales en reintentos.
Los números exactos de cada ciclo van en `data.json.stats` y en el
subtítulo del `source.json`.

## ¿De dónde se recopilan los datos?

`scripts/update.py` descarga y fusiona **50 feeds**. Dedup por
**bundleIdentifier + nombre**: dos apps con el mismo bundle id pero
nombre distinto son **variantes distintas** y se conservan las dos
(YouTube vs YouTubeOLED vs YouTube++, Facebook++ vs FacebookNoAds…).
**El nombre y la descripción (`localizedDescription`) se guardan tal cual
viene de cada fuente** — sin recortar ni reescribir — y las variantes
comparten el **bundleIdentifier original** (sin sufijos numéricos).

### Feeds requeridos (si caen, el run lo avisa)

| Feed | Origen |
|---|---|
| ipaomtk · buildstore · apptesters · nabzclan · cypwn | Los feeds que hardcodea **iosboom.com** en su SPA para alimentar su IPA Library (ipaomtk y BuildStore traen las apps de KAMO HACkS; AppTesters ≈ 11k apps; CyPwn 210 mods) |

### Librerías de mods

| Feed | Origen |
|---|---|
| wuxu · wuxu2 | WuXu's Library (`wuxu-complete-plus.json` y la unificada con emuladores/tweaks) |
| swaggy | swaggyP36000 TrollStore-IPAs |
| quantum · quantum2 | Quantum Source / Quantum Source++ (emuladores y apps modificadas) |
| dvntm0 | dvntm0 AltStore Repo (YouTube, Spotify, redes) |
| driftywinds | DriftyWinds (tweaks inyectados) |
| spotc | SpotC (mods de Spotify) |
| youproextra | YouProEXTRA (YTLite, YTMusicUltimate y clientes de YouTube/YouTube Music) |

### Enlaces directos de Kamo

`lite` / `flekstore` / `unkeyapp` — feeds de KhoIPA que publican los IPAs
de Kamo Hacks con URLs directas (fastsign.dev, s3-storage.flekstore.com,
cdn.unkeyapp.com). Su canal oficial es Telegram (`t.me/kamohacks`); no
tiene JSON propio, por esto sus apps entran por aquí y por BuildStore.

### Agregadores (funden decenas de fuentes)

| Feed | Origen |
|---|---|
| accretion | Accretion — 161 fuentes públicas → ≈5.200 apps únicas |
| rg_merged | R0GUEEE sidestore-sources — fastsign, dsewerek, ittza7aa, neoncat, Riftys… ≈9.500 apps |
| ripestore / altcomplete | RipeStore repos / AltStore Complete (QuarkSources) |
| omni | The Omni Repository |

### Tools, emuladores y oficiales

`kb01111` (Sideload-Sources: Delta, PPSSPP, Dolphin, LBox…), `burrito`,
`livecont` (LiveContainer nightly), `stikdebug` (JIT), `utm`,
`provenance`, `ish`, `oatmeal` (DolphiniOS), `manic`, `flycast`,
`odyssey` (Taurine), `geode`, `crystall1ne` (Pojav), `retrosekai`,
`pokemmo`, `mona`, `sidestore` (SideStore Team Picks).

### Opcionales en reintentos (caídos hoy, se reintentan cada run)

`zxcvbn`, `swaggy-mirror`, `ethmods`, `foxster`, `ucerts`, `minoa`,
`melonnx`, `ignited`, `yattee`, `9ani`, `countdown` — las URLs exactas
están en `scripts/update.py` (lista `FEEDS`). Si alguno vuelve a operar,
sus apps entran solas en el próximo ciclo.

### Canales de Telegram

Los canales de la comunidad también reparten IPAs. Se leen vía su **vista
previa pública** (`t.me/s/<canal>`) con [snscrape](https://github.com/JustAnotherArchivist/snscrape),
sin login ni credenciales. Dos archivos separados:

- **`tg_feeds.json`** — la lista de canales y el tope de mensajes por canal
  (`max_results`). Para añadir/quitar un canal se edita solo este archivo.
- **`scripts/telegram.py`** — el script que obtiene los mensajes: scrapea
  cada canal, extrae los links de descarga **estables** (releases de
  GitHub con `.ipa`/`.tipa` y URLs directas de `.ipa`) y descarta los
  efímeros (CDN de Telegram `telesco.pe`, `tg://`, Mega/Drive) porque
  expiran y no sirven para `source.json`.

Los resultados entran al pipeline como el feed `telegram` (se procesan
**después** de los feeds de webs). Un canal sin vista pública (o que la
desactive) aporta 0 y no rompe el run; si snscrape no está instalado en el
runner, el feed se saltea con aviso y el resto funciona igual.

## Créditos

- **snscrape** ([JustAnotherArchivist/snscrape](https://github.com/JustAnotherArchivist/snscrape),
  GPL-3.0) — herramienta pública de scraping de red social; es la que hace
  posible el feed de Telegram sin credenciales. El workflow la instala de
  GitHub en cada run.

## Qué hace cada archivo

| Archivo | Para qué |
|---|---|
| `scripts/update.py` | Descarga los 50 feeds, dedup por bid+nombre, verifica cada URL de descarga en paralelo (HEAD), y regenera `source.json` + `data.json` |
| `source.json` | Formato **AltStore v2** solo con apps **live**, ordenado (ver abajo) — para LiveContainer/SideStore/AltStore |
| `data.json` | Inventario completo (live + dead + sin URL) para la web, con descripción verbatim |
| `index.html` | Web: buscador, filtros, contadores, botones de descarga y página |
| `pinned.json` | Tus tops: las apps que **siempre** van en primera fila |
| `groups.json` | Grupos destacados (social → music → wuxu) y sus keywords; soporta `src:feed` para agrupar por fuente |
| `.github/workflows/update-ipas.yml` | Auto-actualización cada 6 h + manual (instala snscrape para el feed de Telegram) |
| `tg_feeds.json` | Lista de canales de Telegram y `max_results` por canal — el "feed" del scraper |
| `scripts/telegram.py` | El script que obtiene los mensajes (snscrape) y convierte links estables en apps del pipeline |

## Orden de `source.json`

El orden del JSON es el orden en que las apps se ven en LiveContainer:

```
[ tus tops (pinned.json) ]
[ grupo social: una sola app por familia, la de mayor versión ]
[ grupo music:  idem ]
[ grupo wuxu:   idem, matcheado por su fuente (src:wuxu) ]
[ el resto: versión desc → bundleIdentifier → nombre ]
```

- **Tops**: hoy `InShot`, `Messenger`, `Loon - KamoHack` (sin juegos).
  Para cambiarlos, editá `pinned.json` (nombres exactos de apps live) y
  commiteá.
- **Grupos**: cada app por familia sale **una sola vez, con su última
  versión**; la orden interna es por versión descendente. El orden de
  grupos es el orden de las claves en `groups.json`. Un keyword con
  prefijo `src:` agrupa por fuente de origen (p. ej. `src:wuxu` = todas
  las apps que vienen de WuXu; si WuXu publica algo nuevo, entra al grupo
  solo, sin editar nada).
- Para que el orden nuevo se vea: LiveContainer → tu fuente → **⋯ →
  Refresh** (o quitar y re-pegar la URL).

## Nombres con emojis y descripción

Cada app de `source.json` lleva su nombre real + los emojis que le
aplican:

- **⚙️** — modificada/hackeada (mod, tweak, crack, premium)
- **🟢** — live (URL verificada 200 en el último ciclo)

Ejemplo: `YouTube++ ⚙️🟢` · `Minecraft 🟢`.

En la web los emojis van **luego de la versión** (`Nombre — v1.2.3 ⚙️🟢`);
en LiveContainer van al lado del nombre (la única posición que permite el
formato AltStore).

La **descripción de cada app se guarda tal cual** la publica su fuente
(`localizedDescription` verbatim → `subtitle` y `versions[0]` del
`source.json`; campo `brief` en `data.json`/web). Sin recortar, sin
reescribir: lo que dice la página de recopilación, eso se muestra.

## Cómo se actualiza sola

El workflow corre cada 6 h (y a mano: **Actions → "Update IPA list" → Run
workflow**):

1. `python3 scripts/update.py` — descarga los 50 feeds, verifica ~20.000
   URLs en paralelo.
2. Si algo cambió, commitea `source.json` + `data.json`
   (`auto-update: refresh IPA list`).
3. GitHub Pages re-sirve la web desde `main`.

## Notas

- Los IPAs son de terceros (comunidad sideload); el repo solo indexa y
  verifica enlaces. Contenido crackeado: puede caer por DMCA; los feeds
  de origen son la vía de regeneración.
- Los feeds opcionales intermitentes (los de "reintentos") fallan del
  lado de ellos (503/DNS); el script los reintenta en cada run.
