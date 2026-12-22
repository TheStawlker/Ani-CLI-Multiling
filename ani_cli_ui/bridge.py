"""Pont vers les fonctions réelles de ./ani-cli (aucune réécriture de scraper)."""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

from .errors import UiError
from .failover import BUILTIN_SOURCES, host_rewrites, resolve_source
from .paths import ani_cli_hist_dir, download_dir

SITE_ALIASES = {
    "anidb": "anidb",
    "sama": "sama",
    "anime-sama": "sama",
    "franime": "franime",
    "fr": "franime",
    "aniworld": "aniworld",
    "aw": "aniworld",
}

REQUIRED_FUNCTIONS = (
    "anidb_search",
    "anidb_episodes",
    "anidb_m3u8",
    "sama_search",
    "sama_seasons",
    "sama_eps_rows",
    "franime_search",
    "franime_details",
    "franime_seasons_list",
    "aw_search",
    "aw_seasons",
    "aw_eps_count",
    "get_video_link",
    "extract_video_url",
    "update_history",
)


def find_ani_cli(explicit: str | None = None, project_root: Path | None = None) -> Path:
    candidates = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    env = os.environ.get("ANI_CLI_BIN")
    if env:
        candidates.append(Path(env).expanduser())
    if project_root:
        candidates.append(project_root / "ani-cli")
    which = shutil.which("ani-cli")
    if which:
        candidates.append(Path(which))
    for path in candidates:
        if path.is_file():
            return path.resolve()
    raise UiError("Impossible de trouver le script ./ani-cli.", status=500)


def extract_library(ani_cli_text: str) -> str:
    marker = "\n# MAIN\n"
    if marker not in ani_cli_text:
        raise UiError("Le script ani-cli ne contient pas la section MAIN attendue.", status=500)
    library = ani_cli_text.split(marker, 1)[0]
    missing = [name for name in REQUIRED_FUNCTIONS if f"{name}()" not in library and f"{name} (" not in library]
    # les définitions sont de la forme "name() {"
    missing = [name for name in REQUIRED_FUNCTIONS if not re.search(rf"^{name}\(\)", library, re.M)]
    if missing:
        raise UiError(
            "Fonctions ani-cli introuvables : " + ", ".join(missing),
            status=500,
        )
    return library


def normalize_site(site: str | None) -> str:
    key = (site or "anidb").strip().lower()
    if key not in SITE_ALIASES:
        raise UiError(f"Source inconnue : {site}. Sources ani-cli : anidb, anime-sama, franime, aniworld.")
    return SITE_ALIASES[key]


def _write_curl_wrapper(directory: Path, real_curl: str, rewrites: dict[str, str]) -> Path:
    wrapper = directory / "curl"
    shim = Path(__file__).resolve().parent / "curl_shim.py"
    body = f"""#!/bin/sh
export ANI_CLI_UI_REAL_CURL="{real_curl}"
export ANI_CLI_UI_REWRITES="{os.environ.get("ANI_CLI_UI_REWRITES", "")}"
exec python3 "{shim}" "$@"
"""
    # Les réécritures de cette exécution priment sur l'environnement parent
    if rewrites:
        mapped = ",".join(f"{src}={dst}" for src, dst in rewrites.items())
        body = f"""#!/bin/sh
export ANI_CLI_UI_REAL_CURL="{real_curl}"
export ANI_CLI_UI_REWRITES="{mapped}"
exec python3 "{shim}" "$@"
"""
    wrapper.write_text(body, encoding="utf-8")
    wrapper.chmod(wrapper.stat().st_mode | stat.S_IEXEC)
    return wrapper


BOOTSTRAP = r'''
# --- pont ani-cli-ui : bibliothèque uniquement ---
info() { printf "%s\n" "$*" >&2; }
die() { printf "%s\n" "$*" >&2; exit 1; }

base_api="${ANI_CLI_UI_ANIDB_BASE:-https://anidb.app}"
search_api="${base_api}/browse?q=%s"
desc_api="${base_api}/anime/%s"
episodes_api="${base_api}/api/frontend/anime/%s/episodes"
m3u8_api="${base_api}/api/frontend/episode/%s/languages"

ciphers='ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256:ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384:ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305'
tls13_ciphers='TLS_AES_128_GCM_SHA256:TLS_AES_256_GCM_SHA384:TLS_CHACHA20_POLY1305_SHA256'
agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"

ani_conf="${ANI_CLI_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}/ani-cli/ani-cli.conf}"
[ -f "$ani_conf" ] && . "$ani_conf"

mode="${ANI_CLI_UI_MODE:-${ANI_CLI_MODE:-${mode:-sub}}}"
dub_langs="${ANI_CLI_DUB_LANG:-${dub_langs:-fre eng}}"
forced_lang="${ANI_CLI_UI_LANG:-}"
selected_lang=""
quality="${ANI_CLI_UI_QUALITY:-${ANI_CLI_QUALITY:-${quality:-best}}}"
site="${ANI_CLI_UI_SITE:-anidb}"
case "$site" in
    anime-sama | sama) site=sama ;;
    franime | fr) site=franime ;;
    aniworld | aw) site=aniworld ;;
    anidb | "") site=anidb ;;
esac
sama_domain="${ANI_CLI_UI_SAMA_DOMAIN:-}"
json_bin=""
seasons=""
season_path=""
current_saison=""
details_file=""
sama_data_vostfr=""
sama_data_vf=""
download_dir="${ANI_CLI_DOWNLOAD_DIR:-${download_dir:-.}}"
hist_dir="${ANI_CLI_HIST_DIR:-${hist_dir:-${XDG_STATE_HOME:-$HOME/.local/state}/ani-cli}}"
mkdir -p "$hist_dir"
histfile="$hist_dir/ani-hsts"
[ -f "$histfile" ] || : >"$histfile"

curl_exe="${ANI_CLI_UI_CURL:-}"
if [ -z "$curl_exe" ]; then
    curl_exe=$(dep_ch_failover "curl_firefox135,curl_chrome136,curl_chrome116,curl_ff117,curl") || die "Program curl not found"
fi
case "$(uname -a | cut -d " " -f 1,3-)" in
    *Darwin*) cipher_flag="--ciphers $ciphers --tls13-ciphers $tls13_ciphers" ;;
    *) cipher_flag="" ;;
esac

ui_strip_prefix() {
    printf "%s" "$1" | sed 's|^sama:||; s|^franime:||; s|^aniworld:||; s|@[^@]*$||'
}

ui_search() {
    _q="$1"
    case "$site" in
        sama) sama_search "$_q" ;;
        franime) franime_search "$_q" ;;
        aniworld) aw_search "$_q" ;;
        *)
            _q=$(printf "%s" "$_q" | sed 's| |+|g')
            anidb_search "$_q"
            ;;
    esac
}

ui_seasons() {
    _id="$1"
    case "$site" in
        sama)
            sama_seasons "$(ui_strip_prefix "$_id")"
            ;;
        franime)
            details_file="$(franime_details "$(ui_strip_prefix "$_id")")" || die "Could not fetch anime details!"
            franime_seasons_list "$details_file"
            ;;
        aniworld)
            aw_seasons "$(ui_strip_prefix "$_id")"
            ;;
        *)
            anidb_desc "$_id" || true
            if [ -n "$seasons" ]; then
                printf "%s\n" "$seasons"
            else
                printf "%s\tSaison unique\n" "$_id"
            fi
            ;;
    esac
}

ui_prepare_episodes() {
    anime_id="$1"
    _season="$2"
    case "$site" in
        sama)
            sama_require_domain
            season_path="$_season"
            [ -z "$season_path" ] && season_path="$(printf "%s" "$anime_id" | sed -n 's|^.*@||p')"
            _slug="$(ui_strip_prefix "$anime_id")"
            [ -z "$season_path" ] && season_path="$(sama_seasons "$_slug" | head -n 1 | cut -f 1)"
            [ -z "$season_path" ] && die "No anime seasons found for this entry!"
            anime_id="sama:${_slug}@${season_path}"
            sama_load_episodes
            ;;
        franime)
            current_saison="$_season"
            [ -z "$current_saison" ] && current_saison="$(printf "%s" "$anime_id" | sed -n 's|^.*@||p')"
            _fid="$(ui_strip_prefix "$anime_id")"
            details_file="$(franime_details "$_fid")" || die "Could not fetch anime details!"
            [ -z "$current_saison" ] && current_saison="$(franime_seasons_list "$details_file" | head -n 1 | cut -f 1)"
            [ -z "$current_saison" ] && die "No seasons found!"
            anime_id="franime:${_fid}@${current_saison}"
            franime_load_episodes
            ;;
        aniworld)
            season_path="$_season"
            [ -z "$season_path" ] && season_path="$(printf "%s" "$anime_id" | sed -n 's|^.*@||p')"
            _slug="$(ui_strip_prefix "$anime_id")"
            [ -z "$season_path" ] && season_path="$(aw_seasons "$_slug" | head -n 1 | cut -f 1)"
            [ -z "$season_path" ] && die "No seasons found!"
            anime_id="aniworld:${_slug}@${season_path}"
            aw_load_episodes
            ;;
        *)
            [ -n "$_season" ] && anime_id="$_season"
            anidb_desc "$anime_id" || true
            episode_maps="$(anidb_episodes "$anime_id")"
            ep_list="$(printf "%s" "$episode_maps" | cut -f 2)"
            [ -z "$ep_list" ] && die "No episodes found for this season!"
            ;;
    esac
}

ui_episodes() {
    ui_prepare_episodes "$1" "$2"
    printf "%s\n" "$ep_list"
}

ui_stream() {
    ui_prepare_episodes "$1" "$2"
    ep_no="$3"
    printf "%s" "$ep_list" | grep -q "^${ep_no}$" || die "Invalid episode!"
    get_video_link
    [ -z "$video_link" ] && die "Could not extract any playable stream!"
    printf "URL\t%s\n" "$video_link"
    printf "SITE\t%s\n" "$site"
    printf "ANIME_ID\t%s\n" "$anime_id"
    printf "EPISODE\t%s\n" "$ep_no"
    [ -n "$links" ] && printf "LINKS\t%s\n" "$(printf "%s" "$links" | tr '\n' '|')"
    return 0
}

ui_history() {
    [ -f "$histfile" ] || return 0
    cat "$histfile"
}

cmd="$1"
shift || true
case "$cmd" in
    search) ui_search "$1" ;;
    seasons) ui_seasons "$1" ;;
    episodes) ui_episodes "$1" "$2" ;;
    stream) ui_stream "$1" "$2" "$3" ;;
    history) ui_history ;;
    functions)
        printf "%s\n" anidb_search sama_search franime_search aw_search get_video_link extract_video_url
        ;;
    *) die "Commande de pont inconnue: $cmd" ;;
esac
'''


class AniCliBridge:
    def __init__(self, ani_cli: Path, timeout: int = 180):
        self.ani_cli = Path(ani_cli)
        self.timeout = timeout
        self.library = extract_library(self.ani_cli.read_text(encoding="utf-8", errors="replace"))

    def _env_for(self, site: str, mode: str | None, quality: str | None, lang: str | None, resolve: bool) -> dict:
        env = os.environ.copy()
        env["ANI_CLI_UI_SITE"] = site
        if mode:
            env["ANI_CLI_UI_MODE"] = mode
            env["ANI_CLI_MODE"] = mode
        if quality:
            env["ANI_CLI_UI_QUALITY"] = quality
        if lang:
            env["ANI_CLI_UI_LANG"] = lang
        env["ANI_CLI_HIST_DIR"] = str(ani_cli_hist_dir())
        env["ANI_CLI_DOWNLOAD_DIR"] = str(download_dir())
        skip_resolve = os.environ.get("ANI_CLI_UI_SKIP_RESOLVE") == "1"
        if resolve and not skip_resolve and site in BUILTIN_SOURCES:
            try:
                resolved = resolve_source(site, force=False)
            except UiError:
                resolved = None
            if resolved and resolved.get("active_host"):
                if site == "sama":
                    env["ANI_CLI_UI_SAMA_DOMAIN"] = resolved["active_host"]
                if site == "anidb":
                    env["ANI_CLI_UI_ANIDB_BASE"] = (resolved.get("active_url") or "https://anidb.app").rstrip("/")
                rewrites = host_rewrites(site, resolved)
                if rewrites:
                    env["ANI_CLI_UI_REWRITES"] = ",".join(f"{k}={v}" for k, v in rewrites.items())
        return env

    def run(
        self,
        command: str,
        *args: str,
        site: str = "anidb",
        mode: str | None = None,
        quality: str | None = None,
        lang: str | None = None,
        resolve: bool = True,
    ) -> str:
        site = normalize_site(site) if site in SITE_ALIASES or site in SITE_ALIASES.values() else site
        env = self._env_for(site if site in SITE_ALIASES.values() else "anidb", mode, quality, lang, resolve and site in BUILTIN_SOURCES)
        script = self.library + "\n" + BOOTSTRAP
        with tempfile.TemporaryDirectory(prefix="ani-cli-ui-") as tmp:
            tmp_path = Path(tmp)
            rewrites = {}
            raw = env.get("ANI_CLI_UI_REWRITES") or ""
            for pair in [p for p in raw.split(",") if "=" in p]:
                src, dst = pair.split("=", 1)
                rewrites[src] = dst
            real_curl = env.get("ANI_CLI_UI_CURL") or shutil.which("curl", path=env.get("PATH")) or "curl"
            wrapper = _write_curl_wrapper(tmp_path, real_curl, rewrites)
            env["ANI_CLI_UI_CURL"] = str(wrapper)
            env["PATH"] = str(tmp_path) + os.pathsep + env.get("PATH", "")
            try:
                proc = subprocess.run(
                    ["sh", "-s", "--", command, *args],
                    input=script,
                    text=True,
                    capture_output=True,
                    timeout=self.timeout,
                    env=env,
                    cwd=str(self.ani_cli.parent),
                )
            except subprocess.TimeoutExpired as exc:
                raise UiError("Délai dépassé en interrogeant ani-cli.", status=504) from exc
        if proc.returncode != 0:
            message = (proc.stderr or proc.stdout or "Échec du pont ani-cli.").strip()
            raise UiError(message.splitlines()[-1] if message else "Échec du pont ani-cli.", status=502, details=message)
        return proc.stdout, proc.stderr

    def _stdout(self, *args, **kwargs) -> str:
        out, _err = self.run(*args, **kwargs)
        return out

    def search(self, site: str, query: str) -> list[dict]:
        if not query or not query.strip():
            raise UiError("Saisissez un titre à rechercher.")
        out, err = self.run("search", query.strip(), site=site)
        results = []
        for line in out.splitlines():
            if "\t" not in line:
                continue
            anime_id, title = line.split("\t", 1)
            if anime_id and title:
                results.append({"id": anime_id.strip(), "title": title.strip(), "site": normalize_site(site)})
        if not results:
            detail = (err or "").strip()
            blob = f"{detail} {out}".lower()
            if "cloudflare" in blob or "just a moment" in blob or "attention required" in blob:
                raise UiError(
                    f"La source {site} est bloquée par Cloudflare. Installez curl-impersonate ou réessayez plus tard.",
                    status=502,
                    details=detail or out,
                )
            raise UiError(
                f"Aucun résultat pour « {query.strip()} » sur {site}."
                + (f" {detail.splitlines()[-1]}" if detail else " La source n'a rien renvoyé."),
                status=404,
                details=detail or None,
            )
        return results

    def seasons(self, site: str, anime_id: str) -> list[dict]:
        out = self._stdout("seasons", anime_id, site=site)
        seasons = []
        for line in out.splitlines():
            if not line.strip():
                continue
            if "\t" in line:
                season_id, label = line.split("\t", 1)
            else:
                season_id, label = line.strip(), line.strip()
            seasons.append({"id": season_id.strip(), "label": label.strip()})
        return seasons

    def episodes(self, site: str, anime_id: str, season: str | None = None) -> list[str]:
        out = self._stdout("episodes", anime_id, season or "", site=site)
        return [line.strip() for line in out.splitlines() if line.strip()]

    def stream(self, site: str, anime_id: str, episode: str, season: str | None = None, mode: str | None = None, quality: str | None = None, lang: str | None = None) -> dict:
        out = self._stdout("stream", anime_id, season or "", str(episode), site=site, mode=mode, quality=quality, lang=lang)
        data = {"url": "", "site": normalize_site(site), "anime_id": anime_id, "episode": str(episode), "links": []}
        for line in out.splitlines():
            if "\t" not in line:
                continue
            key, value = line.split("\t", 1)
            if key == "URL":
                data["url"] = value.strip()
            elif key == "SITE":
                data["site"] = value.strip()
            elif key == "ANIME_ID":
                data["anime_id"] = value.strip()
            elif key == "EPISODE":
                data["episode"] = value.strip()
            elif key == "LINKS":
                data["links"] = [part for part in value.split("|") if part]
        if not data["url"]:
            raise UiError("ani-cli n'a renvoyé aucun flux vidéo.", status=502)
        return data

    def history_lines(self) -> list[dict]:
        out = self._stdout("history", site="anidb", resolve=False)
        items = []
        for line in out.splitlines():
            parts = line.split("\t")
            if len(parts) < 3:
                continue
            items.append({"episode": parts[0], "id": parts[1], "title": parts[2]})
        return items
