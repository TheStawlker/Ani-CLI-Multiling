"""Point d'entrée de l'interface graphique ani-cli."""

from __future__ import annotations

import argparse
import os
import sys
import threading
import webbrowser
from pathlib import Path

from .bridge import find_ani_cli
from .errors import UiError
from .paths import ensure_runtime_dirs
from .server import AppState, bind_with_fallback


def project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ani-cli-ui",
        description="Interface graphique locale style Netflix pour ani-cli.",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Adresse d'écoute (défaut: 127.0.0.1, 0.0.0.0 pour le réseau local / TV)")
    parser.add_argument("--port", type=int, default=8765, help="Port d'écoute (défaut: 8765, bascule automatique si occupé)")
    parser.add_argument("--no-open", action="store_true", help="Ne pas ouvrir le navigateur automatiquement")
    parser.add_argument("--ani-cli", dest="ani_cli", default=None, help="Chemin du script ani-cli")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = project_root()
    try:
        ani_cli = find_ani_cli(args.ani_cli, root)
        ensure_runtime_dirs()
        state = AppState(root, ani_cli)
        httpd, port, switched = bind_with_fallback(args.host, args.port, state)
    except UiError as exc:
        print(f"Erreur : {exc.message}", file=sys.stderr)
        return 1

    display_host = args.host if args.host not in {"0.0.0.0", "::"} else "127.0.0.1"
    url = f"http://{display_host}:{port}/"
    lan_hint = ""
    if args.host in {"0.0.0.0", "::"}:
        lan_hint = f"\nÉcoute réseau local : http://<ip-de-cette-machine>:{port}/"

    if switched:
        print(f"Le port {args.port} est occupé, bascule automatique sur le port {port}.")
    print("ani-cli-ui est prêt.")
    print(f"Interface disponible : {url}{lan_hint}")
    print(f"Pont ani-cli : {ani_cli}")
    print("Arrêt : Ctrl+C")

    if not args.no_open:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nArrêt de ani-cli-ui.")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
