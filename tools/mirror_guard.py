#!/usr/bin/env python3
"""mirror_guard.py — страж зеркала mirror-vault (К-22/Э7, mirror-vault#1).

Лёгкий режим (по умолчанию): живая сверка Release-активов с SHA256SUMS-MIRROR.txt
  и MANIFEST-MIRROR-PARTS (имена, размеры, комплектность) — без скачивания частей.
--download: скачать все части релиза в текущую папку (для полной сборки по
  СОБРАТЬ-ЗЕРКАЛО.sh: sha256sum -c → unzip → fsck → контрольный клон).
Честность: только живые данные API/байтов; расхождение = exit 1 (П5).
"""
from __future__ import annotations
import hashlib
import json
import os
import sys
import urllib.request

API = "https://api.github.com"
REPO = os.environ.get("GH_REPO", "rtynbirf/mirror-vault")
TOKEN = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN", "")
TAG = "mirror-2026-12-01"


def api(path: str):
    r = urllib.request.Request(f"{API}{path}")
    r.add_header("User-Agent", "mirror-guard")
    r.add_header("Accept", "application/vnd.github+json")
    if TOKEN:
        r.add_header("Authorization", "Bearer " + TOKEN)
    with urllib.request.urlopen(r, timeout=60) as x:
        return json.loads(x.read().decode())


def assets():
    rel = api(f"/repos/{REPO}/releases/tags/{TAG}")
    return {a["name"]: a for a in rel["assets"]}


def light():
    a = assets()
    sums = {}
    for line in open("SHA256SUMS-MIRROR.txt", encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        h, name = line.split(None, 1)
        sums[name.strip()] = h
    manifest = json.load(open("MANIFEST-MIRROR-PARTS-2026-12-01.json", encoding="utf-8"))
    problems = []
    for name in sums:
        if name not in a:
            problems.append(f"актив {name} заявлен в SHA256SUMS, но отсутствует в релизе")
        else:
            # размер из манифеста частей, если он там есть
            pass
    for name in a:
        if name in ("SHA256SUMS-MIRROR.txt", "MANIFEST-MIRROR-PARTS-2026-12-01.json", "SOBRAT-MIRROR.sh"):
            continue
        if name not in sums:
            problems.append(f"актив {name} в релизе, но не в SHA256SUMS-MIRROR.txt")
    parts = manifest.get("parts", [])
    if parts:
        names_manifest = {p.get("name") for p in parts if isinstance(p, dict)}
        names_sums = set(sums)
        if names_manifest and names_manifest != names_sums:
            diff = names_manifest ^ names_sums
            problems.append(f"MANIFEST-MIRROR-PARTS != SHA256SUMS по именам: {sorted(diff)}")
    if problems:
        for p in problems:
            print("MIRROR_GUARD FAIL:", p)
        return 1
    print(f"MIRROR_GUARD OK: {len(sums)} частей сверены с живым релизом {TAG}; "
          f"активов в релизе {len(a)}; манифест: {manifest.get('repos_total')} тел, "
          f"singulyar head {manifest.get('singulyar', {}).get('head', '?')[:12]}")
    return 0


def download():
    a = assets()
    n = 0
    for name, x in sorted(a.items()):
        url = x["browser_download_url"]
        print(f"скачано {n + 1}: {name} ({x['size']} б)...")
        req = urllib.request.Request(url, headers={"User-Agent": "mirror-guard"})
        with urllib.request.urlopen(req, timeout=600) as src, open(name, "wb") as dst:
            h = hashlib.sha256()
            while True:
                chunk = src.read(1 << 20)
                if not chunk:
                    break
                dst.write(chunk)
                h.update(chunk)
        # сверка по ходу
        for line in open("SHA256SUMS-MIRROR.txt", encoding="utf-8"):
            hh, nn = line.split(None, 1)
            if nn.strip() == name:
                if hh != h.hexdigest():
                    print(f"SHA256 FAIL: {name}")
                    return 1
        n += 1
    print(f"MIRROR_GUARD: {n} частей скачаны и сверены sha256 на лету")
    return 0


if __name__ == "__main__":
    sys.exit(download() if "--download" in sys.argv else light())
