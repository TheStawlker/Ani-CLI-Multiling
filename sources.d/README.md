# Sources custom (`sources.d/`)

Chaque sous-dossier est un plugin :

```
sources.d/ma-source/
  source.json
  plugin.sh
```

`source.json` :

```json
{
  "id": "ma-source",
  "name": "Ma source",
  "homepage": "https://exemple.test/",
  "fallbacks": ["https://miroir.exemple.test/"],
  "command": "./plugin.sh",
  "enabled": true
}
```

Le script reçoit :

- `search <requête>` → lignes `id<TAB>titre`
- `seasons <id>` → lignes `id_saison<TAB>libellé`
- `episodes <id> <saison>` → un numéro d'épisode par ligne
- `stream <id> <saison> <épisode> <mode>` → URL du flux
- `ping` → `ok`

L'interface normalise automatiquement l'identifiant (minuscules, sans accents, espaces → tirets) et affiche toute erreur dans un toast.
