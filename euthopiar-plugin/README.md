# XalyX Anime FR — Euthopiar prototype

Prototype de découverte d'animes en français, préparé dans un dossier isolé. Aucun fichier existant du projet Ani-CLI n'est modifié.

## Objectif
- Priorité d'affichage : VF, puis VOSTFR.
- Métadonnées et correspondance de titres via des catalogues publics.
- Référentiel de plateformes officielles et liens de recherche vers leurs catalogues.
- Configuration des plateformes séparée du code, pour pouvoir mettre à jour les liens officiels sans modifier le plugin.

## Limite importante
Cette première version est un **socle de conception**, pas encore un fournisseur de lecture Euthopiar prêt à installer. L'interface documentée des fournisseurs Euthopiar attend des flux vidéo. Un catalogue de plateformes légales et des liens de recherche ne sont pas des flux vidéo et ne doivent pas être présentés comme tels.

Le projet ne collecte pas de flux depuis Senpai, Anime-Sama, Franime ou des miroirs, ne contourne pas leurs protections et ne résout pas leurs domaines de remplacement.

## Fichiers
- `sources.json` : registre éditable des plateformes officielles.
- `provider.js` : fonctions de normalisation et de classement linguistique, sans extraction de flux.
- `README.md` : périmètre et état du prototype.

## Langues
Les libellés sont normalisés en `VF`, `VOSTFR` ou `UNKNOWN`. La priorité VF/VOSTFR est une règle de tri, pas une affirmation de disponibilité : la langue doit être confirmée par la plateforme source.

## Prochaine étape technique
Pour une intégration réellement installable dans Euthopiar, il faut une extension d'interface/catalogue qui puisse ouvrir des liens externes officiels, ou une API documentée d'un service légal qui fournisse des flux autorisés. Le contrat `getStreams(tmdbId, mediaType, season, episode, extraArgs)` seul ne suffit pas à afficher un catalogue de liens externes.
