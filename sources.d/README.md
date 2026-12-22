# Sources custom (`sources.d/`)

Ce dossier accueille **uniquement** les sources que vous ajoutez vous-même.
Le projet ne fournit aucun scraper ni domaine de streaming tiers.

## Emplacements

| Dossier | Rôle |
|---|---|
| `sources.d/` (dépôt) | Plugins livrés avec le projet (`demo-local`) |
| `~/.config/ani-cli/sources.d/` | Vos plugins personnels |

Un plugin est un dossier contenant au minimum `manifest.json`.

## Manifeste

```json
{
  "id": "ma-source",
  "name": "Ma source",
  "version": "1.0.0",
  "description": "Catalogue personnel",
  "type": "adapter",
  "adapter": "adapter.py",
  "catalog": "catalog.json",
  "base_url": "https://media.exemple.local",
  "fallback_urls": ["https://media-secours.exemple.local"],
  "health_path": "/health",
  "enabled": true,
  "capabilities": ["home", "search", "items", "episodes", "stream", "open", "health"]
}
```

- `id` : identifiant stable (`a-z`, `0-9`, `.`, `_`, `-`)
- `base_url` : URL fournie **par vous**. Laissez vide pour une source locale
- `fallback_urls` : hôtes de secours, essayés dans l'ordre si `base_url` est injoignable
- `health_path` : chemin optionnel sondé après résolution
- `adapter` : script exécutable (`.py` lancé avec `python3`, sinon exécuté tel quel)
- `type: catalog` : pas d'adaptateur, le serveur lit `catalog.json`

Les URL de `base_url` / `fallback_urls` sont résolues ainsi :

1. suivi des redirections HTTP 301/302/303/307/308 ;
2. sonde de disponibilité (`health_path` ou `/`) ;
3. mise en cache (TTL configurable, 300 s par défaut) ;
4. bascule vers l'URL suivante en cas d'échec.

Rafraîchissement manuel :

```sh
./ani-cli-ui sources refresh ma-source
```

ou le bouton **Rafraîchir** dans l'onglet Sources.

## Contrat de l'adaptateur

L'adaptateur reçoit une action en premier argument. Il écrit **un objet JSON** sur stdout.
Les variables d'environnement suivantes sont fournies :

| Variable | Contenu |
|---|---|
| `ANI_SOURCE_ID` | Identifiant du plugin |
| `ANI_SOURCE_DIR` | Dossier du plugin |
| `ANI_SOURCE_BASE_URL` | URL résolue (après failover) |
| `ANI_SOURCE_ACTION` | Action demandée |

### `home`

```sh
./adapter.py home
```

```json
{"featured": {"id": "x", "title": "…"}, "rows": [{"id": "r", "title": "…", "items": []}], "items": []}
```

### `search <query>`

```json
{"results": [{"id": "x", "title": "Titre", "synopsis": "…", "poster": "#334455", "year": 2024}]}
```

### `items <id>`

Fiche détaillée (titre, synopsis, genres, poster, etc.).

### `episodes <id>`

```json
{"item_id": "x", "episodes": [{"id": "1", "number": 1, "title": "Pilote"}]}
```

### `stream <id> <episode>`

```json
{"url": "https://media.exemple.local/x/1.mp4", "type": "mp4", "title": "Titre — Pilote"}
```

`url` peut être `http(s)`, un fichier local, ou `/plugin-media/<id>/fichier.mp4`.

### `open <id> <episode>`

Optionnel. L'adaptateur peut ouvrir le média lui-même et renvoyer `{"ok": true}`.

### `health`

```json
{"ok": true}
```

Un code de sortie non nul ou un JSON invalide est traité comme une erreur de source.

## Catalogue minimal (`type: catalog`)

```json
{
  "featured": "film-1",
  "rows": [{"id": "tous", "title": "Tous", "items": ["film-1"]}],
  "items": [
    {
      "id": "film-1",
      "title": "Film 1",
      "synopsis": "…",
      "episodes": [
        {"id": "1", "number": 1, "title": "Film", "stream": {"url": "/chemin/local.mp4", "type": "mp4"}}
      ]
    }
  ]
}
```

## Activer, désactiver, tester

Depuis l'interface : onglet **Sources**.

Depuis le terminal :

```sh
./ani-cli-ui sources list
./ani-cli-ui sources disable demo-local
./ani-cli-ui sources enable demo-local
./ani-cli-ui sources test demo-local
```

La configuration d'activation est enregistrée dans `~/.config/ani-cli/ui.json`.

## Exemple livré

`sources.d/demo-local/` est un plugin mock local. Il n'interroge aucun site distant.
Utilisez-le pour valider l'interface, la lecture, le téléchargement et les playlists.
