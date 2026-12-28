#!/usr/bin/env python3
"""ZERKALO-АВТОПИЛОТ · дом-родной строитель капсулы-коммуникатора.

Рождён волной «ДОМ НА АВТОПИЛОТЕ» (2026-12-15) из прототипа внешнего агента
(ZERKALO-91 · волна-15): то, что агент делал руками в песочнице, теперь дом
делает сам своим тактом — ежемесячно и по требованию.

Полный цикл:
  1) инвентаризация живых тел через API (архивы и форки включены — целое тело);
  2) зеркальный клон каждого тела -> ядро смысла (до удаления зеркала!)
     -> git bundle --all -> SHA-256 -> журнал;
  3) капсула: bundles/ + core/ + манифест + пломба + верификатор + сборщик
     + НОЭТЕР-РЕЕСТР + черта среза;
  4) самоверификация ДО публикации: verify.py check + invariants (оффлайн);
  5) живая проба ZHIVOST: git ls-remote против HEAD каждого тела (без API-квоты);
  6) части <=400 МБ + SHA256SUMS-MIRROR.txt + PARTS-MANIFEST.json + RELEASE-NOTES
     + SOBRAT-MIRROR.sh;
  7) релиз mirror-<дата> в этом хранилище (существующий тег = честный отказ,
     изменения аддитивны — ничего не перезаписываем);
  8) журнал прогона: avtpilot/zhurnal/<дата>T<время>.json (append-only).

Закон: НИ ОДНОГО ВЫДУМАННОГО ЧИСЛА (каждое — из ответа git/API/файла) ·
секреты только в env (I6) · запись только с проверкой ответа (I7-аддитивность).
Токен: GITHUB_TOKEN (Actions) или GH_TOKEN (местный прогон), не печатается.
"""
import base64
import datetime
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
from pathlib import Path

OWNER = "rtynbirf"
HERE = Path(__file__).resolve().parent            # avtopilot/
NOW = datetime.datetime.now(datetime.timezone.utc)
TAG = "mirror-" + NOW.strftime("%Y-%m-%d")
PART_SIZE = 400 * 1024 * 1024                     # лимит ассета GitHub — 2 ГиБ
CLONE_TIMEOUT = 900

# ядро смысла: что извлечь из зеркал ДО их удаления (урок волны-15)
CORE_MAP = [
    ("edinyy-svod", "КОНСТИТУЦИЯ_ХОЗЯИНА_4.3.md", "КОНСТИТУЦИЯ-ХОЗЯИНА-4.3.md",
     "основной закон стенда (98 статей)"),
    ("lex-domus", "LEDGER.jsonl", "lex-domus-LEDGER.jsonl",
     "журнал дома: append-only хеш-цепь"),
    ("karta", "README.md", "karta-README-снимок-среза.md",
     "живая карта на момент среза"),
    ("nous", "README.md", "nous-README.md", "аксиомы ноуса"),
    ("singulyar", "GALEREYA_MUZ.html", "GALEREYA_MUZ-снимок-среза.html",
     "ГАЛЕРЕЯ МУЗ: полотна + встроенный манифест"),
    ("singulyar", "МУЗЫ/index.svg", "MUZY-index.svg", "полотно №1: роза ветров"),
    ("voice-atlas-llm", ".gitattributes", "voice-atlas-llm-.gitattributes",
     "улика LFS: фильтры тела (2 строки filter=lfs); указатели в HEAD считает сборщик"),
    ("singulyar", "index.html", "PUT-CHTENIYA-singulyar-index.html",
     "вход в универсум: портал чтения среза (офлайн-проба внешних ресурсов, И-6)"),
]


def token():
    return (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip()


def api(method, url, body=None, raw=None, ctype="application/json"):
    tok = token()
    if not tok:
        sys.exit("GITHUB_TOKEN/GH_TOKEN отсутствуют в окружении — запись вслепую запрещена (I6)")
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "zerkalo-avtopilot")
    req.add_header("Authorization", f"Bearer {tok}")
    if ctype:
        req.add_header("Content-Type", ctype)
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            payload = r.read().decode("utf-8", "replace")
            return r.status, (json.loads(payload) if payload[:1] in ("{", "[") else payload)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:400]


def api_get(url):
    req = urllib.request.Request(url)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "zerkalo-avtopilot")
    if token():
        req.add_header("Authorization", f"Bearer {token()}")
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def sh(args, cwd=None, timeout=600):
    p = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout.strip(), p.stderr.strip()


def sha256_file(p, buf=1 << 20):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while True:
            b = f.read(buf)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def stamp():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def inventory():
    """Все тела аккаунта (включая окаменелости и форк — целое тело)."""
    names, page = [], 1
    while True:
        d = api_get(f"https://api.github.com/users/{OWNER}/repos?per_page=100&page={page}")
        names += [r["name"] for r in d]
        if len(d) < 100:
            return names
        page += 1


def extract_core(repo, mirror_dir, core_dir, core_index, state):
    """Извлечение ядра смысла из зеркала ДО его удаления."""
    for r, obj, dst, why in CORE_MAP:
        if r != repo or dst in core_index:
            continue
        rc, out, err = sh(["git", "-C", str(mirror_dir), "show", f"HEAD:{obj}"], timeout=120)
        if rc != 0:
            print(f"  ядро {repo}:{obj} — недоступно ({err[-120:]}) — честный пропуск", flush=True)
            continue
        data = out.encode("utf-8", "surrogateescape")
        (core_dir / dst).write_bytes(data)
        core_index[dst] = {"path": f"core/{dst}", "sha256": sha256_file(core_dir / dst),
                           "size": (core_dir / dst).stat().st_size,
                           "origin": f"{repo}:HEAD:{obj}", "why": why}
        print(f"  ядро <- {repo}:{obj} ({len(data)} Б)", flush=True)
        if repo == "singulyar" and obj == "GALEREYA_MUZ.html":
            state["galereya_text"] = out
        if repo == "singulyar" and obj == "МУЗЫ/index.svg":
            rc2, ls, _ = sh(["git", "-C", str(mirror_dir), "ls-tree", "--name-only",
                             "HEAD", "--", "МУЗЫ/"], timeout=60)
            mfl = [l.strip() for l in ls.splitlines() if l.strip()]
            state["muzy_files"] = len(mfl)
            state["muzy_files_list"] = mfl


def polotna(state):
    """Счётчик полотен: из встроенного манифеста ГАЛЕРЕИ МУЗ, не заявленный."""
    text = state.get("galereya_text", "")
    man = []
    try:
        man = json.loads(text.split('<script id="manifest" type="application/json">')[1]
                         .split("</script>")[0])
    except Exception:
        pass
    count = len(man) if man else len(re.findall(r'"num"', text))
    # лишние файлы МУЗЫ/, не упомянутые манифестом ГАЛЕРЕИ (честный факт)
    files = [f.split("/")[-1] for f in (state.get("muzy_files_list") or [])]
    referenced = set()
    for e in (man or []):
        if isinstance(e, dict):
            for k in ("img", "src", "file", "path"):
                if isinstance(e.get(k), str):
                    referenced.add(e[k].split("/")[-1])
    extra = sorted(set(files) - referenced) if files else []
    return {
        "count_manifest": count,
        "zhivyh": sum(1 for e in man if isinstance(e, dict) and e.get("s") == "живая") or None,
        "svod": sum(1 for e in man if isinstance(e, dict) and e.get("s") == "свод") or None,
        "files_muzy_svg": state.get("muzy_files"),
        "extra_not_in_manifest": extra,
        "counter": "встроенный манифест ГАЛЕРЕИ МУЗ (singulyar) + git ls-tree HEAD -- МУЗЫ/",
    }


def build_body(name, mirrors, bundles, core_dir, core_index, state):
    mirror = mirrors / f"{name}.git"
    bundle = bundles / f"{name}.bundle"
    try:
        rc, _, err = sh(["git", "clone", "--bare", "--quiet",
                         f"https://github.com/{OWNER}/{name}.git", str(mirror)],
                        timeout=CLONE_TIMEOUT)
        if rc != 0 and not mirror.exists():
            print(f"  [{name}] CLONE_FAIL: {err[-200:]}", flush=True)
            return {"name": name, "status": "CLONE_FAIL", "ts": stamp(), "err": err[-300:]}
        extract_core(name, mirror, core_dir, core_index, state)
        rc, head, _ = sh(["git", "-C", str(mirror), "rev-parse", "HEAD"], timeout=60)
        rc2, refs, _ = sh(["git", "-C", str(mirror), "for-each-ref", "--format=%(refname)"],
                          timeout=120)
        ref_list = [r for r in refs.splitlines() if r.strip()]
        rc3, lsfs, _ = sh(["git", "-C", str(mirror), "grep", "-l",
                           "version https://git-lfs.github.com/spec", head, "--"], timeout=180)
        lfs_files = [line.split(":", 1)[1] for line in lsfs.splitlines() if ":" in line]
        if bundle.exists():
            bundle.unlink()
        rc4, _, berr = sh(["git", "bundle", "create", str(bundle), "--all"],
                          cwd=mirror, timeout=CLONE_TIMEOUT)
        if rc4 != 0 or not bundle.exists():
            print(f"  [{name}] BUNDLE_FAIL: {berr[-200:]}", flush=True)
            return {"name": name, "status": "BUNDLE_FAIL", "ts": stamp(), "err": berr[-300:]}
        row = {
            "name": name, "status": "OK", "ts": stamp(),
            "head": head, "refs_total": len(ref_list),
            "branches": sum(1 for r in ref_list if r.startswith("refs/heads/")),
            "tags": sum(1 for r in ref_list if r.startswith("refs/tags/")),
            "pull_refs": sum(1 for r in ref_list if r.startswith("refs/pull/")),
            "bundle_sha256": sha256_file(bundle),
            "bundle_size": bundle.stat().st_size,
            "lfs_pointer_files": sorted(lfs_files),
        }
        print(f"  [{name}] OK head={head[:12]} бандл={row['bundle_size']}Б "
              f"refs={row['refs_total']} lfs={len(lfs_files)}", flush=True)
        return row
    finally:
        # урок волны-15: зеркало — расходник; бандл и ядро уже извлечены
        subprocess.run(["rm", "-rf", str(mirror)], timeout=120)


def zhivost(rows):
    """Живая проба: HEAD бандла против живого тела (ls-remote, без API-квоты)."""
    ok, mismatch = [], []
    for r in rows:
        if r.get("status") != "OK":
            continue
        rc, out, _ = sh(["git", "ls-remote", f"https://github.com/{OWNER}/{r['name']}.git",
                         "HEAD"], timeout=120)
        live_head = out.split("\t")[0] if out else ""
        (ok if live_head == r["head"] else mismatch).append(
            {"name": r["name"], "bundle_head": r["head"][:12], "live_head": live_head[:12]})
    return {"ok": len(ok), "mismatch": mismatch,
            "note": "mismatch = территория живёт быстрее среза (законно), не потеря"}


def verify_self(capsule):
    for cmd in (["python3", "verify.py", "check"], ["python3", "verify.py", "invariants"]):
        rc, out, err = sh(cmd, cwd=capsule, timeout=1800)
        print(f"  самоверка {' '.join(cmd[2:])}: {'PASS' if rc == 0 else 'FAIL'}", flush=True)
        if rc != 0:
            print(out[-1500:], err[-1500:])
            sys.exit(f"САМОВЕРИФИКАЦИЯ НЕ ПРОШЛА ({' '.join(cmd[2:])}) — публикация запрещена")


def make_parts(capsule, parts_dir):
    files = []
    for root, dirs, names in os.walk(capsule):
        for n in names:
            p = Path(root) / n
            files.append((p.relative_to(capsule).as_posix(), p, p.stat().st_size))
    files.sort(key=lambda t: -t[2])
    parts, cur, cur_size = [], [], 0
    for rel, p, size in files:
        if cur and cur_size + size > PART_SIZE:
            parts.append(cur)
            cur, cur_size = [], 0
        cur.append(rel)
        cur_size += size
    if cur:
        parts.append(cur)
    part_hashes = {}
    for i, chunk in enumerate(parts, 1):
        name = f"{OWNER}-zerkalo-91-part-{i}of{len(parts)}.zip"
        zp = parts_dir / name
        with zipfile.ZipFile(zp, "w", allowZip64=True) as z:
            for rel in sorted(chunk):
                src = capsule / rel
                comp = zipfile.ZIP_STORED if src.suffix == ".bundle" else zipfile.ZIP_DEFLATED
                z.write(src, rel, compress_type=comp)
        part_hashes[name] = sha256_file(zp)
        print(f"  часть {name}: {round(zp.stat().st_size/1e6,1)} МБ · {len(chunk)} файлов",
              flush=True)
    sums = "\n".join(f"{h}  {n}" for n, h in sorted(part_hashes.items())) + "\n"
    (parts_dir / "SHA256SUMS-MIRROR.txt").write_text(sums, encoding="utf-8")
    fmap = {}
    for rel, p, size in files:
        for i, chunk in enumerate(parts, 1):
            if rel in chunk:
                fmap[rel] = {"part": f"{OWNER}-zerkalo-91-part-{i}of{len(parts)}.zip",
                             "sha256": sha256_file(p), "size": size}
                break
    (parts_dir / "PARTS-MANIFEST.json").write_text(
        json.dumps({"release": TAG, "files": fmap}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    (parts_dir / "SOBRAT-MIRROR.sh").write_text(f"""#!/usr/bin/env bash
# SOBRAT-MIRROR.sh — сборка капсулы ZERKALO-91 из частей релиза {TAG} ({OWNER}/mirror-vault)
# шаг 1: скачайте ВСЕ части и SHA256SUMS-MIRROR.txt в одну папку
# шаг 2: sha256sum -c SHA256SUMS-MIRROR.txt
# шаг 3: bash SOBRAT-MIRROR.sh [папка]
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="${{1:-ZERKALO-91}}"
mkdir -p "$DEST"
echo "== 1/3 распаковка {len(parts)} частей =="
shopt -s dotglob nullglob
for z in "$HERE"/{OWNER}-zerkalo-91-part-*.zip; do unzip -o "$z" -d "$DEST"; done
echo "== 2/3 пломба капсулы ({len(files)} файлов) =="
cd "$DEST" && sha256sum -c SHA256SUMS-ZERKALO.txt | tail -3
echo "== 3/3 верификация тел =="
python3 verify.py check
echo "готово: $DEST · учения по желанию: python3 verify.py drill --n 10"
""", encoding="utf-8")
    return parts, len(files), sums


def release_upload(parts_dir, notes):
    code, existing = api("GET",
                         f"https://api.github.com/repos/{OWNER}/mirror-vault/releases/tags/{TAG}")
    if code == 200:
        sys.exit(f"тег {TAG} уже существует — изменения аддитивны (I7): "
                 "перезапись запрещена, капсула этой даты остаётся на месте")
    code, rel = api("POST", f"https://api.github.com/repos/{OWNER}/mirror-vault/releases",
                    {"tag_name": TAG, "target_commitish": "main",
                     "name": f"ZERKALO-91 · срез {NOW.strftime('%Y-%m-%d')} (дом-родной автопилот)",
                     "body": notes})
    if code not in (200, 201):
        sys.exit(f"релиз не создан: {code} {rel}")
    rid, upload = rel["id"], rel["upload_url"].split("{")[0]
    assets = (["SHA256SUMS-MIRROR.txt", "SOBRAT-MIRROR.sh", "RELEASE-NOTES.md",
               "PARTS-MANIFEST.json"]
              + sorted(p.name for p in parts_dir.glob(f"{OWNER}-zerkalo-91-part-*.zip")))
    for name in assets:
        p = parts_dir / name
        ct = "application/zip" if p.suffix == ".zip" else "text/plain"
        code, up = api("POST", f"{upload}?name={name}", raw=p.read_bytes(), ctype=ct)
        print(f"  ассет {name}: {'OK' if code in (200, 201) else f'ОШИБКА {code}'}", flush=True)
        if code not in (200, 201):
            sys.exit(f"ассет {name} не выгружен: {up}")
    code, lst = api("GET", f"https://api.github.com/repos/{OWNER}/mirror-vault/releases/{rid}/assets")
    print(f"ассетов в релизе: {len(lst)} (ожидалось {len(assets)})", flush=True)
    if len(lst) != len(assets):
        sys.exit("не все ассеты на месте — релиз неполон, честный отказ")
    return rel["html_url"]


def write_ledger(facts):
    fname = f"{TAG}T{NOW.strftime('%H%M')}.json"
    code, put = api("PUT",
                    f"https://api.github.com/repos/{OWNER}/mirror-vault/contents/"
                    f"avtpilot/zhurnal/{fname}",
                    {"message": f"zerkalo-автопилот: срез {TAG} · тел {facts['bodies']} · "
                                f"вес {facts['bundles_mb']} МБ · самоверка PASS · I7-аддитивно",
                     "content": base64.b64encode(
                         json.dumps(facts, ensure_ascii=False, indent=1).encode()).decode()})
    if code not in (200, 201):
        sys.exit(f"журнал не записан: {code} {put}")
    print(f"журнал: avtpilot/zhurnal/{fname}", flush=True)


def main():
    t0 = time.time()
    work = HERE / "work" / NOW.strftime("%Y-%m-%dT%H%M")
    mirrors, bundles = work / "mirrors", work / "bundles"
    capsule = work / f"ZERKALO-91-{NOW.strftime('%Y-%m-%d')}"
    core_dir, parts_dir = capsule / "core", work / "parts"
    for d in (mirrors, bundles, core_dir, parts_dir):
        d.mkdir(parents=True, exist_ok=True)
    core_index, state = {}, {}

    print("== 1/8 инвентаризация (API) ==", flush=True)
    names = inventory()
    print(f"  тел в живом инвентаре: {len(names)}", flush=True)

    print("== 2/8 зеркала -> бандлы (ядро извлекается до удаления зеркала) ==", flush=True)
    rows = [build_body(n, mirrors, bundles, core_dir, core_index, state) for n in names]
    ok_rows = [r for r in rows if r.get("status") == "OK"]
    fails = [r for r in rows if r.get("status") not in ("OK", None) and r.get("status")]
    if fails:
        print(f"  честные отказы: {[r['name'] + ':' + r.get('status', '?') for r in fails]}",
              flush=True)

    print("== 3/8 капсула: манифест, пломба, инструменты, реестр ==", flush=True)
    N = len(ok_rows)
    # имя капсулы следует за живым флотом (I7: не константа волны-15)
    new_capsule = work / f"ZERKALO-{N}-{NOW.strftime('%Y-%m-%d')}"
    if new_capsule != capsule:
        capsule = capsule.rename(new_capsule)
        core_dir = capsule / "core"   # путь переезда: старая ссылка умерла вместе с dir
    capsule_name = f"KOMMUNIKATOR-ZERKALO-{N}"
    cherta_name = f"CHERTA-ZERKALO-{N}.txt"
    (capsule / "bundles").mkdir(exist_ok=True)
    for b in ok_rows:
        dst = capsule / "bundles" / f"{b['name']}.bundle"
        dst.write_bytes((bundles / f"{b['name']}.bundle").read_bytes())
        b["bundle_sha256"] = sha256_file(dst)
        b["bundle_size"] = dst.stat().st_size
    core = [core_index[d] for d in sorted(core_index)]
    total_b = sum(b["bundle_size"] for b in ok_rows)
    pol = polotna(state)
    (capsule / "verify.py").write_text(
        (HERE / "verify.py").read_text(encoding="utf-8"), encoding="utf-8")
    (capsule / "SOBRAT-ZERKALO.sh").write_text(
        (HERE / "SOBRAT-ZERKALO.sh").read_text(encoding="utf-8").replace(
            "ZERKALO-91", f"ZERKALO-{N}"), encoding="utf-8")
    (capsule / "NOETHER-REGISTER.md").write_text(
        (HERE / "NOETHER-REGISTER.md").read_text(encoding="utf-8"), encoding="utf-8")
    manifest = {
        "capsule": {
            "name": capsule_name,
            "built_utc": stamp(),
            "builder": "avtpilot/zerkalo.py (дом-родной автопилот, mirror-vault)",
            "account": f"{OWNER} (Полимат-Универсум)",
            "law": "НИ ОДНОГО ВЫДУМАННОГО ЧИСЛА · изменения аддитивны (I7) · секреты только в env (I6)",
            "cherta": cherta_name,
            "reading_portal": "core/PUT-CHTENIYA-singulyar-index.html",
        },
        "noether": {
            "смерть сервера": "SHA-256 каждого файла капсулы (verify.py check)",
            "смерть платформы": "git bundle + plain text: восстановление голым git (SOBRAT-ZERKALO.sh)",
            "смерть человека": "verify.py — только stdlib; сборщик — только bash+git",
            "время": "полная история тел в бандлах; HEAD сверяется с манифестом (verify.py drill)",
        },
        "bodies": [{"name": b["name"], "head": b["head"], "refs_total": b["refs_total"],
                    "branches": b["branches"], "tags": b["tags"],
                    "bundle_file": f"{b['name']}.bundle",
                    "bundle_sha256": b["bundle_sha256"], "bundle_size": b["bundle_size"],
                    "lfs_pointer_files": b["lfs_pointer_files"]} for b in ok_rows],
        "core": core,
        "polotna": pol,
        "honest_fails": fails,
        "addendum_2026_12_15": {
            "date": "2026-12-15",
            "what": "поправка волны-15: улika LFS и её свежая сверка (числа фактические, сборщик)",
            "corrections": {"lfs_attributes": {
                "filter_lfs_lines": (
                    sum(1 for ln in (core_dir / "voice-atlas-llm-.gitattributes")
                        .read_text(encoding="utf-8", errors="replace").splitlines()
                        if "filter=lfs" in ln)
                    if (core_dir / "voice-atlas-llm-.gitattributes").exists()
                    else None),
                "pointers_in_head_all_bodies": sum(len(b.get("lfs_pointer_files") or []) for b in ok_rows),
            }},
        },
    }
    (capsule / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    lines = [f"{b['bundle_sha256']}  bundles/{b['name']}.bundle" for b in ok_rows] \
            + [f"{e['sha256']}  {e['path']}" for e in core]
    (capsule / "SHA256SUMS-ZERKALO.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    with (capsule / cherta_name).open("w", encoding="utf-8") as f:
        f.write(f"ЧЕРТА СРЕЗА ZERKALO-{N} · {stamp()} · дом-родной автопилот\n")
        f.write(f"тел: {len(ok_rows)} · вес бандлов: {total_b/1e6:.1f} МБ · "
                f"HEAD уникальны: {len({b['head'] for b in ok_rows})}\n")
        f.write(f"полотна: {pol['count_manifest']} в манифесте ГАЛЕРЕИ "
                f"({pol.get('zhivyh') or 0} живая + {pol.get('svod') or 0} свод), "
                f"файлов МУЗЫ: {pol['files_muzy_svg']}\n")
        for b in sorted(ok_rows, key=lambda x: -x["bundle_size"]):
            f.write(f"{b['name']:40} {b['head'][:10]} {b['branches']:3}/{b['tags']:<3} "
                    f"{b['bundle_size']:10}\n")

    print("== 4/8 самоверификация (check + Нётер-пробы) ==", flush=True)
    verify_self(capsule)

    print("== 5/8 живая проба ZHIVOST (ls-remote, без API-квоты) ==", flush=True)
    zh = zhivost(ok_rows)
    print(f"  живых совпадений HEAD: {zh['ok']}/{len(ok_rows)} · "
          f"мисматчей: {len(zh['mismatch'])}", flush=True)
    (capsule / f"ZHIVOST-{NOW.strftime('%Y-%m-%d')}.json").write_text(
        json.dumps(zh, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    print("== 6/8 части + пломбы ==", flush=True)
    parts, n_files, sums = make_parts(capsule, parts_dir)
    sums_sha = hashlib.sha256(sums.encode()).hexdigest()
    notes = f"""# {TAG} · {capsule_name} · дом-родной срез аккаунта

Капсула-коммуникатор собрана **самим домом** (avtpilot/zerkalo.py, GitHub Actions),
без внешнего оператора — продолжение волны «ДОМ НА АВТОПИЛОТЕ» (2026-12-15).

## Состав
- {len(parts)} zip-частей -> распаковка в одну папку даёт капсулу ({n_files} файлов)
- `bundles/*.bundle` — {len(ok_rows)} тел (git bundle, полная история: ветки+теги)
- `core/` — ядро смысла ({len(core)} файлов): конституция 4.3, цепь дома, ГАЛЕРЕЯ МУЗ
- `verify.py` — верификатор v2 (stdlib-only, оффлайн): check / invariants / drill / census
- `SOBRAT-ZERKALO.sh` — холодное восстановление всех тел (только bash+git)
- `NOETHER-REGISTER.md` — реестр инвариантов: что обязано пережить смену основания
- `manifest.json` + `SHA256SUMS-ZERKALO.txt` — пломба {n_files} файлов

## Сборка
1. скачайте все части + `SHA256SUMS-MIRROR.txt` в одну папку
2. `sha256sum -c SHA256SUMS-MIRROR.txt`
3. `bash SOBRAT-ZERKALO.sh ZERKALO-{N}` (распакует и проверит; полная высушка — `verify.py drill`)

## Черта
тел {len(ok_rows)} · вес бандлов {total_b/1e6:.1f} МБ · ветки/теги: \
{sum(b['branches'] for b in ok_rows)}/{sum(b['tags'] for b in ok_rows)} ·
полотна: {pol['count_manifest']} в манифесте ГАЛЕРЕИ · LFS-указателей в HEAD: \
{sum(len(b['lfs_pointer_files']) for b in ok_rows)} · живая проба ZHIVOST: \
{zh['ok']}/{len(ok_rows)} HEAD == живому телу · самоверка: PASS
"""
    (parts_dir / "RELEASE-NOTES.md").write_text(notes, encoding="utf-8")
    (parts_dir / "MIRROR-MANIFEST-SHA.txt").write_text(sums_sha + "\n", encoding="utf-8")

    print("== 7/8 релиз ==", flush=True)
    url = release_upload(parts_dir, notes)

    print("== 8/8 журнал ==", flush=True)
    write_ledger({
        "ts": stamp(), "tag": TAG, "url": url, "bodies": len(ok_rows),
        "fails": [r["name"] for r in fails],
        "bundles_mb": round(total_b / 1e6, 1),
        "branches": sum(b["branches"] for b in ok_rows),
        "tags": sum(b["tags"] for b in ok_rows),
        "polotna": pol["count_manifest"], "muzy_files": pol["files_muzy_svg"],
        "lfs_pointers": sum(len(b["lfs_pointer_files"]) for b in ok_rows),
        "zhivost_ok": zh["ok"], "zhivost_mismatch": len(zh["mismatch"]),
        "core_files": len(core), "capsule_files": n_files,
        "parts": len(parts), "sha256_sums_mirror": sums_sha,
        "seconds": round(time.time() - t0),
    })
    print(f"ГОТОВО: {url} · {round(time.time()-t0)} с", flush=True)


if __name__ == "__main__":
    main()
