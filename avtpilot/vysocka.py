#!/usr/bin/env python3
"""ВЫСУШКА-АВТОПИЛОТ · еженедельное доказательство восстановимости.

Дом сам устраивает себе DR-учения (disaster recovery drill), как будто сервера нет:
  1) найти свежий релиз mirror-2026-* в этом хранилище (API);
  2) скачать его части + SHA256SUMS-MIRROR.txt (публичные ассеты);
  3) проверить пломбу частей (sha256 каждой части);
  4) распаковать части -> капсула; проверить пломбу капсулы (verify.py check);
  5) Нётер-пробы инвариантов (verify.py invariants);
  6) ВЫСУШКА: поднять N случайных тел из холода
     (git clone из bundle -> fsck --full -> HEAD против манифеста);
  7) журнал прогона: avtpilot/vysocka/<дата>T<время>.json (append-only).

Код выхода: 0 = PASS, 1 = FAIL. Токен — только для записи журнала (I6).
"""
import argparse
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

OWNER = "rtynbirf"
HERE = Path(__file__).resolve().parent
NOW = datetime.now(timezone.utc)


def token():
    return (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip()


def api(method, url, body=None):
    tok = token()
    if not tok:
        sys.exit("GITHUB_TOKEN/GH_TOKEN отсутствуют — запись журнала вслепую запрещена (I6)")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "vysocka-avtopilot")
    req.add_header("Authorization", f"Bearer {tok}")
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            payload = r.read().decode("utf-8", "replace")
            return r.status, (json.loads(payload) if payload[:1] in ("{", "[") else payload)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:300]


def download(url, dest):
    req = urllib.request.Request(url)
    req.add_header("User-Agent", "vysocka-avtopilot")
    with urllib.request.urlopen(req, timeout=900) as r, open(dest, "wb") as f:
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            f.write(b)


def sh(args, cwd=None, timeout=1800):
    p = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout.strip(), p.stderr.strip()


def stamp():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=10, help="тел в высушке")
    ap.add_argument("--seed", type=int, default=None)
    args = ap.parse_args()
    seed = args.seed if args.seed is not None else int(NOW.strftime("%Y%m%d%H"))
    t0 = time.time()
    work = HERE / "work" / f"vysocka-{NOW.strftime('%Y-%m-%dT%H%M')}"
    parts_dir, caps_dir = work / "parts", work / "kapsula"
    parts_dir.mkdir(parents=True, exist_ok=True)
    caps_dir.mkdir(parents=True, exist_ok=True)
    facts = {"ts": stamp(), "seed": seed, "steps": []}

    print("== 1/6 свежий релиз-зеркало ==", flush=True)
    code, rels = api("GET", f"https://api.github.com/repos/{OWNER}/mirror-vault/releases?per_page=30")
    if code != 200:
        sys.exit(f"релизы недоступны: {code}")
    tags = sorted((r["tag_name"] for r in rels if re.match(r"^mirror-\d{4}-\d{2}-\d{2}$", r["tag_name"])),
                  reverse=True)
    if not tags:
        sys.exit("зеркальных релизов mirror-2026-* нет — высушке нечего поднимать")
    tag = tags[0]
    rel = next(r for r in rels if r["tag_name"] == tag)
    assets = {a["name"]: a["browser_download_url"] for a in rel["assets"]}
    print(f"  релиз: {tag} · ассетов: {len(assets)}", flush=True)
    facts["tag"], facts["assets"] = tag, len(assets)

    print("== 2/6 скачать части + пломбу ==", flush=True)
    need = [n for n in assets if re.match(rf"^{OWNER}-zerkalo-91-part-\d+of\d+\.zip$", n)]
    need += ["SHA256SUMS-MIRROR.txt"]
    for n in need:
        download(assets[n], parts_dir / n)
        print(f"  {n}: {(parts_dir / n).stat().st_size} Б", flush=True)
    if "SHA256SUMS-MIRROR.txt" not in assets:
        sys.exit("в релизе нет SHA256SUMS-MIRROR.txt — пломбы нет, высушка честно провалена")
    facts["parts_downloaded"] = len(need) - 1

    print("== 3/6 пломба частей ==", flush=True)
    sums = {}
    for line in (parts_dir / "SHA256SUMS-MIRROR.txt").read_text(encoding="utf-8").splitlines():
        if line.strip():
            h, n = line.split(maxsplit=1)
            sums[n.strip()] = h
    bad = [n for n, h in sums.items()
           if hashlib.sha256((parts_dir / n).read_bytes()).hexdigest() != h]
    if bad:
        sys.exit(f"ПЛОМБА ЧАСТЕЙ НЕ СОШЛАСЬ: {bad} — порча на пути, высушка остановлена")
    print(f"  частей проверено: {len(sums)} · расхождений 0", flush=True)
    facts["parts_seal_ok"] = len(sums)

    print("== 4/6 распаковка + пломба капсулы ==", flush=True)
    for n in sorted(sums):
        with zipfile.ZipFile(parts_dir / n) as z:
            z.extractall(caps_dir)
        (parts_dir / n).unlink()  # урок песочницы: часть освобождается сразу после распаковки
    rc, out, err = sh(["python3", "verify.py", "check"], cwd=caps_dir, timeout=1800)
    print("  " + "\n  ".join(out.splitlines()[-3:]), flush=True)
    if rc != 0:
        sys.exit("ПЛОМБА КАПСУЛЫ НЕ СОШЛАСЬ — содержимое повреждено")
    rc, out, err = sh(["python3", "verify.py", "invariants"], cwd=caps_dir, timeout=1800)
    inv_ok = rc == 0
    print("  Нётер-пробы: " + ("PASS" if inv_ok else "FAIL"), flush=True)
    facts["capsule_seal"], facts["noether"] = "PASS", ("PASS" if inv_ok else "FAIL")

    print(f"== 5/6 ВЫСУШКА: {args.n} тел из холода, seed={seed} ==", flush=True)
    rc, out, err = sh(["python3", "verify.py", "drill", "--n", str(args.n),
                       "--seed", str(seed)], cwd=caps_dir, timeout=1800)
    print("  " + "\n  ".join(out.splitlines()[-4:]), flush=True)
    drill_ok = rc == 0
    facts["drill"] = ("PASS" if drill_ok else "FAIL")
    m = re.search(r"высушка: OK (\d+) / FAIL (\d+)", out)
    if m:
        facts["drill_ok"], facts["drill_fail"] = int(m.group(1)), int(m.group(2))

    print("== 6/6 журнал ==", flush=True)
    facts["verdict"] = "PASS" if (drill_ok and inv_ok) else "FAIL"
    facts["seconds"] = round(time.time() - t0)
    fname = f"{NOW.strftime('%Y-%m-%dT%H%M')}.json"
    code, put = api("PUT",
                    f"https://api.github.com/repos/{OWNER}/mirror-vault/contents/"
                    f"avtpilot/vysocka/{fname}",
                    {"message": f"высушка-автопилот: {tag} · drill {facts.get('drill')} · "
                                f"Нётер {facts.get('noether')} · пломбы PASS",
                     "content": base64.b64encode(
                         json.dumps(facts, ensure_ascii=False, indent=1).encode()).decode()})
    if code not in (200, 201):
        sys.exit(f"журнал не записан: {code} {put}")
    print(f"  журнал: avtpilot/vysocka/{fname}", flush=True)
    print(f"ВЕРДИКТ: {facts['verdict']} · {facts['seconds']} с", flush=True)
    sys.exit(0 if facts["verdict"] == "PASS" else 1)


if __name__ == "__main__":
    main()
