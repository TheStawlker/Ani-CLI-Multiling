#!/usr/bin/env python3
"""Adaptateur curl du pont : réécrit les hôtes et normalise les réponses pour ani-cli."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed


def _real_curl() -> str:
    return os.environ.get("ANI_CLI_UI_REAL_CURL") or "curl"


def _rewrites() -> list[tuple[str, str]]:
    raw = os.environ.get("ANI_CLI_UI_REWRITES") or ""
    pairs = []
    for item in raw.split(","):
        if "=" in item:
            src, dst = item.split("=", 1)
            if src and dst:
                pairs.append((src, dst))
    return pairs


def _rewrite_arg(arg: str) -> str:
    for src, dst in _rewrites():
        arg = arg.replace(src, dst)
    return arg


def _url_from_args(args: list[str]) -> str:
    for arg in reversed(args):
        if arg.startswith("http://") or arg.startswith("https://"):
            return arg
    return ""


def _strip_marks(data: bytes) -> bytes:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return data
    return text.replace("<mark>", "").replace("</mark>", "").encode("utf-8")


def _looks_like_legacy_episodes(data: bytes) -> bool:
    text = data.decode("utf-8", errors="replace")
    return "var eps" in text and "http" in text and "lien:" not in text


def _synthesize_episodes(url: str) -> bytes | None:
    parsed = urllib.parse.urlparse(url)
    if not parsed.path.endswith("/episodes.js"):
        return None
    page_url = url[: -len("episodes.js")]
    request = urllib.request.Request(
        page_url,
        headers={
            "User-Agent": os.environ.get(
                "ANI_CLI_UI_UA",
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            ),
            "Referer": f"{parsed.scheme}://{parsed.netloc}/",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            html = response.read().decode("utf-8", errors="replace")
    except Exception:
        return None
    token_match = re.search(r'var epsJeton = "([^"]+)"', html)
    arrays = re.findall(r"var eps(\d+)\s*=\s*(\[[^\]]*\])", html)
    if not arrays:
        return None
    token = token_match.group(1) if token_match else ""
    cache_dir = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    cache_root = os.path.join(cache_dir, "ani-cli-ui", "episodes")
    os.makedirs(cache_root, exist_ok=True)
    cache_key = hashlib.sha1(f"v2-multiline|{url}|{token}".encode("utf-8")).hexdigest()
    cache_file = os.path.join(cache_root, cache_key + ".js")
    if os.path.isfile(cache_file) and os.path.getmtime(cache_file) > (__import__("time").time() - 1800):
        return open(cache_file, "rb").read()

    parsed_arrays = []
    lien_ids = []
    for index, raw in arrays:
        try:
            values = json.loads(raw)
        except json.JSONDecodeError:
            values = re.findall(r'"([^"]+)"', raw)
        parsed_arrays.append((index, values))
        for value in values:
            if isinstance(value, str) and value.startswith("lien:"):
                lien_ids.append(value.split(":", 1)[1])

    resolved_map = {}
    ua = request.headers["User-agent"]

    def resolve_one(lien_id: str) -> tuple[str, str]:
        api = f"{parsed.scheme}://{parsed.netloc}/api/lien.php?j={urllib.parse.quote(token)}&l={urllib.parse.quote(lien_id)}"
        try:
            req = urllib.request.Request(api, headers={"User-Agent": ua, "Referer": page_url})
            with urllib.request.urlopen(req, timeout=15) as resp:
                payload = json.loads(resp.read().decode("utf-8", errors="replace"))
            player = payload.get("u") or ""
            return lien_id, player if player.startswith("http") else ""
        except Exception:
            return lien_id, ""

    if token and lien_ids:
        with ThreadPoolExecutor(max_workers=12) as pool:
            futures = [pool.submit(resolve_one, lien_id) for lien_id in dict.fromkeys(lien_ids)]
            for future in as_completed(futures):
                lien_id, player = future.result()
                resolved_map[lien_id] = player

    lines = []
    for index, values in parsed_arrays:
        resolved = []
        for value in values:
            if isinstance(value, str) and value.startswith("http"):
                resolved.append(value)
            elif isinstance(value, str) and value.startswith("lien:"):
                resolved.append(resolved_map.get(value.split(":", 1)[1], ""))
            else:
                resolved.append("")
        # Format multi-ligne attendu par sama_eps_rows() dans ani-cli
        lines.append(f"var eps{index} = [")
        for item in resolved:
            lines.append("'" + item.replace("'", "") + "',")
        lines.append("];")
    payload = ("\n".join(lines) + "\n").encode("utf-8")
    with open(cache_file, "wb") as handle:
        handle.write(payload)
    return payload


def main() -> int:
    args = [_rewrite_arg(arg) for arg in sys.argv[1:]]
    url = _url_from_args(args)
    proc = subprocess.run([_real_curl(), *args], capture_output=True)
    stdout = proc.stdout or b""
    output_path = None
    for i, arg in enumerate(args):
        if arg in {"-o", "--output"} and i + 1 < len(args):
            output_path = args[i + 1]

    payload = stdout
    if output_path and output_path != "/dev/null" and os.path.isfile(output_path):
        payload = open(output_path, "rb").read()

    if url.endswith("/episodes.js") and not _looks_like_legacy_episodes(payload):
        synthesized = _synthesize_episodes(url)
        if synthesized:
            payload = synthesized
            if output_path and output_path != "/dev/null":
                with open(output_path, "wb") as handle:
                    handle.write(payload)
            else:
                stdout = payload
            if output_path in {None, "/dev/null"}:
                sys.stdout.buffer.write(stdout)
            elif "-w" in args or "--write-out" in args:
                sys.stdout.buffer.write(stdout)
            if proc.stderr:
                sys.stderr.buffer.write(proc.stderr)
            return 0

    stdout = _strip_marks(stdout)
    if output_path and output_path != "/dev/null" and os.path.isfile(output_path):
        with open(output_path, "wb") as handle:
            handle.write(_strip_marks(open(output_path, "rb").read()))
    sys.stdout.buffer.write(stdout)
    if proc.stderr:
        sys.stderr.buffer.write(proc.stderr)
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
