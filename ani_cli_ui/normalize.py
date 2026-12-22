"""Normalisation des identifiants de sources custom."""

from __future__ import annotations

import re
import unicodedata

from .errors import UiError

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def strip_accents(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def normalize_source_id(raw_id: str | None, display_name: str | None = None) -> str:
    """Minuscules, sans accents, espaces -> tirets. Repli sur le nom affiché."""
    candidates = []
    if raw_id and str(raw_id).strip():
        candidates.append(str(raw_id).strip())
    if display_name and str(display_name).strip():
        candidates.append(str(display_name).strip())
    if not candidates:
        raise UiError("Indiquez un nom affiché pour créer la source.")

    last_error = None
    for candidate in candidates:
        slug = strip_accents(candidate).lower()
        slug = slug.replace("_", "-")
        slug = _SLUG_RE.sub("-", slug).strip("-")
        slug = re.sub(r"-{2,}", "-", slug)
        if slug:
            if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
                last_error = "Identifiant invalide après normalisation."
                continue
            if slug in BUILTIN_IDS:
                raise UiError(
                    f"L'identifiant « {slug} » est réservé à une source déjà fournie par ani-cli."
                )
            return slug
        last_error = "Impossible de normaliser l'identifiant."

    # Repli explicite : conserver le nom affiché s'il reste utilisable tel quel
    fallback = (display_name or raw_id or "").strip()
    if fallback:
        return fallback
    raise UiError(last_error or "Impossible de normaliser l'identifiant de la source.")


BUILTIN_IDS = {
    "anidb",
    "sama",
    "anime-sama",
    "franime",
    "fr",
    "aniworld",
    "aw",
}
