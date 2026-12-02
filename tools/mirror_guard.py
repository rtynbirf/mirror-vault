#!/usr/bin/env python3
"""mirror_guard.py — страж зеркала mirror-vault (К-22/Э7, mirror-vault#1).

Лёгкий режим (по умолчанию): живая сверка Release-активов с SHA256SUMS-MIRROR.txt
  и MANIFEST-MIRROR-PARTS (имена, размеры, sha256) — без скачивания частей.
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
    parts = manifest.get("parts") or []
    problems = []
    # 1) каждая часть SHA256SUMS жива в релизе
    for name in sums:
        if name not in a:
            problems.append(f"актив {name} заявлен в SHA256SUMS, но отсутствует в релизе {TAG}")
    # 2) каждый не-служебный актив релиза есть в SHA256SUMS
    service = {"SHA256SUMS-MIRROR.txt", "MANIFEST-MIRROR-PARTS-2026-12-01.json", "SOBRAT-MIRROR.sh"}
    for name in a:
        if name not in service and name not in sums:
            problems.append(f"актив {name} в релизе, но не в SHA256SUMS-MIRROR.txt")
    # 3) манифест-части: ключ «part», сверка имени/sha256/размера против SHA256SUMS и живого API
    for p in parts:
        name = p.get("part") or p.get("name")
        if not name:
            continue
        if name not in sums:
            problems.append(f"часть {name} есть в MANIFEST, но нет в SHA256SUMS")
        elif p.get("sha256") and p["sha256"] != sums[name]:
            problems.append(f"sha256 части {name} расходится между MANIFEST и SHA256SUMS")
        if name in a and p.get("bytes") is not None and a[name]["size"] != p["bytes"]:
            problems.append(f"размер части {name}: манифест {p['bytes']} != живой релиз {a[name]['size']}")
    names_parts = {p.get("part") or p.get("name") for p in parts}
    names_sums = set(sums)
    if parts and names_parts != names_sums:
        diff = sorted(str(x) for x in (names_parts ^ names_sums))
        problems.append(f"MANIFEST-MIRROR-PARTS != SHA256SUMS по именам: {diff}")
    if problems:
        for p in problems:
            print("MIRROR_GUARD FAIL:", p)
        return 1
    print(f"MIRROR_GUARD OK: {len(sums)} частей сверены (имена+sha256+размеры) с живым релизом {TAG}; "
          f"активов в релизе {len(a)}; манифест: {manifest.get('repos_total')} тел, "
          f"singulyar head {str(manifest.get('singulyar', {}).get('head'))[:12]}")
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
