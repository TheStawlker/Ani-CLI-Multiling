#!/usr/bin/env python3
"""curl factice : répond selon l'URL pour exercer les vrais parseurs d'ani-cli."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PAGES = ROOT / "pages"


def url_from_args(args: list[str]) -> str:
    for arg in reversed(args):
        if arg.startswith("http://") or arg.startswith("https://"):
            return arg
    return ""


def main() -> int:
    args = sys.argv[1:]
    url = url_from_args(args)
    write_out = None
    output = None
    i = 0
    while i < len(args):
        if args[i] in {"-w", "--write-out"} and i + 1 < len(args):
            write_out = args[i + 1]
        if args[i] in {"-o", "--output"} and i + 1 < len(args):
            output = args[i + 1]
        i += 1

    body = b""
    code = "200"
    effective = url
    if "/browse?q=" in url or "anidb.app/browse" in url:
        body = (PAGES / "anidb-search.html").read_bytes()
    elif "anime-sama." in url and url.rstrip("/").count("/") == 2:
        # page d'accueil pour la résolution de domaine
        body = b"ok"
        effective = url if url.endswith("/") else url + "/"
    elif "fetch.php" in url:
        body = (PAGES / "sama-search.html").read_bytes()
    elif "api.franime.fr/api/animes" in url:
        body = (PAGES / "franime-animes.json").read_bytes()
    elif "aniworld.to/ajax/search" in url:
        body = (PAGES / "aniworld-search.json").read_bytes()
    else:
        body = b"ok"

    if output and output != "/dev/null":
        Path(output).write_bytes(body)
    elif output == "/dev/null":
        pass
    else:
        sys.stdout.buffer.write(body)

    if write_out:
        rendered = write_out.replace("%{http_code}", code).replace("%{url_effective}", effective).replace("%{redirect_url}", "")
        sys.stdout.write(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
