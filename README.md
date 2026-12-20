# Kamo Hacks — IPA Links

Lista de 175 apps moddeadas de KAMO HACkS extraídas del feed oficial de
iosboom (buildstore.json del repo `drphe/KhoIPA`), el feed que alimenta la
librería gratuita de https://iosboom.com/ipa-library.

## Contenido

- `kamo-apps.json` — 175 apps: nombre, bundleIdentifier, versión, fecha,
  tamaño (MB), icono, feed de origen y:
  - `page_url` — página de descarga en builds.io (`https://builds.io/apps/{bundleId}`)
  - `ipa_url` — URL directa del IPA (vacía en todas: el feed de Kamo no
    expone enlaces directos; la descarga pasa por el signer de builds.io)

## Origen de los feeds (iosboom)

iosboom.com agrega estos 6 feeds hardcodeados en su SPA:

| Feed | URL |
|---|---|
| ipaomtk | https://raw.githubusercontent.com/drphe/KhoIPA/main/upload/ipaomtk.json |
| buildstore | https://raw.githubusercontent.com/drphe/KhoIPA/refs/heads/main/upload/repo.buildstore.json |
| minoa | https://raw.githubusercontent.com/M1noa/Sideload-Tools/main/merged-apps-original-links-no-pal.json |
| ucerts | https://repo.ucerts.io |
| apptesters | https://repository.apptesters.org/ |
| nabzclan | https://appstore.nabzclan.vip/repos/scarlet.php |

Si un fetch directo falla, iosboom lo enrutó por `https://trystore.net/api/repo?url=<URL>`.

Regenerar la lista:

```bash
curl -sL https://raw.githubusercontent.com/drphe/KhoIPA/refs/heads/main/upload/repo.buildstore.json \
 | python3 -c "import json,sys; [print(a['name']) for a in json.load(sys.stdin)['apps'] if 'kamo' in (a.get('developerName') or '').lower()]"
```
