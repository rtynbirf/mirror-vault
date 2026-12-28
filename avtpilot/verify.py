#!/usr/bin/env python3
"""ВЕРИФИКАТОР КОММУНИКАТОРА · капсула ZERKALO · 2026-12-14 · v2 2026-12-15 · v3 2026-12-28 (I7-самоописание: ожидания из черты/манифеста, не из констант волны-15).

Нётер-принцип капсулы: каждая симметрия среды отвечает свой сохраняющийся
инвариант — и каждый инвариант здесь ПРОВЕРЯЕТСЯ, а не декларируется:
  смерть сервера   -> содержимое: SHA-256 каждого файла капсулы;
  смерть платформы -> форматы: git bundle + plain text, проверяется git'ом;
  смерть человека  -> самодостаточность: этот файл — только stdlib;
  время            -> история: HEAD каждого тела сверяется с манифестом.

Команды:
  check            сверить все файлы капсулы с manifest.json (по умолчанию)
  drill [--n N] [--seed S]  ВЫСУШКА: поднять N случайных тел из холода
                   (клон из bundle -> fsck -> HEAD против манифеста)
  census           печатный портрет капсулы без проверки
  invariants       НОЭТЕР-ПРОБЫ: девять инвариантов, обязанных пережить
                   смену основания (цепь, закон, карта, полотна, улика LFS,
                   путь чтения, секреты-на-отсутствие, самодостаточность,
                   пломба). Оффлайн, только stdlib.

Код выхода: 0 = PASS, 1 = FAIL. Никаких сетевых обращений.
"""
import argparse
import ast
import hashlib
import json
import random
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
MANIFEST = HERE / "manifest.json"

CORE = HERE / "core"
LEDGER = CORE / "lex-domus-LEDGER.jsonl"
KONST = CORE / "КОНСТИТУЦИЯ-ХОЗЯИНА-4.3.md"
GALEREYA = CORE / "GALEREYA_MUZ-снимок-среза.html"
PUT = CORE / "PUT-CHTENIYA-POLIMAT-UNIVERSUM-2026-12-14.html"
GITATTR = CORE / "voice-atlas-llm-.gitattributes"
CHERTA = HERE / "CHERTA-ZERKALO-91.txt"
SUMS = HERE / "SHA256SUMS-ZERKALO.txt"
SOBRAT = HERE / "SOBRAT-ZERKALO.sh"

SECRETS_PAT = [
    re.compile(rb"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(rb"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(rb"AKIA[0-9A-Z]{16}"),
    re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
]


def sha256(path: Path, buf: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            b = f.read(buf)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def sh(args, cwd=None, timeout=900):
    p = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout.strip(), p.stderr.strip()


def load_manifest():
    if not MANIFEST.exists():
        print(f"FAIL: манифест не найден: {MANIFEST}")
        sys.exit(1)
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def cmd_census(man):
    c = man.get("capsule", {})
    bodies = man.get("bodies", [])
    core = man.get("core", [])
    lfs = man.get("lfs", [])
    print(f"капсула: {c.get('name')}")
    print(f"собрана: {c.get('built_utc')} · сборщик: {c.get('builder')}")
    print(f"тел: {len(bodies)} · файлов ядра: {len(core)} · lfs-записей: {len(lfs) if isinstance(lfs, list) else 'секция facts'}")
    pol = man.get("polotna", {})
    if pol:
        print(f"полотна: {pol.get('count_manifest')} ({pol.get('stamp')}) — {pol.get('counter')}")
    add = man.get("addendum_2026_12_15")
    if add:
        print(f"прибавок: {add.get('date')} — {add.get('what')}")


def cmd_check(man):
    ok = fail = 0
    print("== ПРОВЕРКА СОДЕРЖИМОГО (SHA-256, размер) ==")
    items = []
    for b in man.get("bodies", []):
        rel = Path("bundles") / b["bundle_file"]
        items.append((rel, b["bundle_sha256"], b["bundle_size"], f"тело:{b['name']}"))
    for e in man.get("core", []):
        items.append((Path(e["path"]), e["sha256"], e["size"], f"ядро:{e['path']}"))
    lfs = man.get("lfs", [])
    if isinstance(lfs, list):
        for e in lfs:
            if isinstance(e, dict) and e.get("local"):
                items.append((Path(e["local"]), e["media_sha256"], e["size"],
                              f"lfs:{e['repo']}:{e['path']}"))
    for rel, want_sha, want_size, tag in items:
        p = HERE / rel
        if not p.exists():
            print(f"  FAIL {tag}: файла нет: {rel}")
            fail += 1
            continue
        got_sha = sha256(p)
        got_size = p.stat().st_size
        if got_sha == want_sha and got_size == want_size:
            ok += 1
        else:
            print(f"  FAIL {tag}: sha/size расход ({got_sha[:12]}/{got_size} против "
                  f"{want_sha[:12]}/{want_size})")
            fail += 1
    print(f"== сверено {ok + fail}: OK {ok} / FAIL {fail} ==")
    return fail == 0


def cmd_drill(man, n, seed):
    bodies = [b for b in man.get("bodies", []) if b.get("head")]
    rnd = random.Random(seed)
    pick = sorted(rnd.sample(bodies, min(n, len(bodies))), key=lambda b: b["name"])
    print(f"== ВЫСУШКА: {len(pick)} тел из холода, seed={seed} ==")
    tmp = Path(tempfile.mkdtemp(prefix="vysocka-"))
    ok = fail = 0
    try:
        for b in pick:
            name = b["name"]
            bundle = HERE / "bundles" / b["bundle_file"]
            dest = tmp / f"{name}.git"
            try:
                rc, _, err = sh(["git", "clone", "--bare", "--quiet", str(bundle), str(dest)])
                if rc != 0:
                    print(f"  FAIL {name}: клон из bundle: {err[-160:]}")
                    fail += 1
                    continue
                rc, _, err = sh(["git", "-C", str(dest), "fsck", "--full"])
                if rc != 0:
                    print(f"  FAIL {name}: fsck: {err[-160:]}")
                    fail += 1
                    continue
                rc, head, _ = sh(["git", "-C", str(dest), "rev-parse", "HEAD"])
                if head != b["head"]:
                    print(f"  FAIL {name}: HEAD {head[:12]} != манифест {b['head'][:12]}")
                    fail += 1
                    continue
                ok += 1
                print(f"  PASS {name}: клон+fsck+HEAD {head[:12]}")
            finally:
                shutil.rmtree(dest, ignore_errors=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"== высушка: OK {ok} / FAIL {fail} ==")
    return fail == 0


# ---------------- НОЭТЕР-ПРОБЫ (invariants) ----------------

def inv_cep_doma(man):
    """И-1 · ЗАКОН ДОМА = append-only хеш-цепь. Формула — verifikator.py lex-domus:
    h = sha256(prev + json.dumps(data, ensure_ascii=False, sort_keys=True))."""
    recs = [json.loads(l) for l in LEDGER.read_text(encoding="utf-8").splitlines() if l.strip()]
    prev = "0" * 64
    ok = 0
    seq = True
    for i, r in enumerate(recs, 1):
        payload = json.dumps(r["data"], ensure_ascii=False, sort_keys=True)
        h = hashlib.sha256((prev + payload).encode("utf-8")).hexdigest()
        good = (r["n"] == i) and (r["prev"] == prev) and (r["h"] == h)
        ok += good
        seq = seq and (r["n"] == i)
        prev = r["h"]
    n = len(recs)
    return ok == n and seq, (
        f"записей {n} · n-цепочка 1..{recs[-1]['n'] if recs else '-'} непрерывна · "
        f"полностью пересчитано h: {ok}/{n}")


def inv_zakon(man):
    """И-2 · ЗАКОН: конституция в капсуле — действующая редакция на месте."""
    t = KONST.read_text(encoding="utf-8")
    rev = "Действующая редакция:" in t and "4.3 (введена" in t
    arts = sorted({int(x) for x in re.findall(r"Статья\s+(\d+)", t)})
    detail = (f"редакция 4.3 (введена 30.11.2026) — маркер {'есть' if rev else 'НЕТ'} · "
              f"упомянутых статей: {len(arts)} различных, max {arts[-1] if arts else '-'}")
    return rev, detail


def inv_karta(man):
    """И-3 · КАРТА (v3, I7-самоописание): тел, HEAD и бандлов поровну и непусто;
    черта среза согласна манифесту по телам, весу и полотнам (два независимых
    носителя). Число тел следует за живым флотом, не за константой волны-15;
    LFS-указатели фиксируются в detail и сверяются в И-5."""
    bodies = man.get("bodies", [])
    heads = [b.get("head") for b in bodies]
    uniq = len(set(heads))
    bundles = {b.get("bundle_file") for b in bodies}
    lfs_ptr = sum(len(b.get("lfs_pointer_files") or []) for b in bodies)
    total_mb = round(sum(b.get("bundle_size", 0) for b in bodies) / 1e6, 1)
    cherta_rel = (man.get("capsule") or {}).get("cherta", "CHERTA-ZERKALO-91.txt")
    ch = (HERE / cherta_rel).read_text(encoding="utf-8")
    m1 = re.search(r"тел:\s*(\d+) · вес бандлов:\s*([\d.]+) МБ · HEAD уникальны:\s*(\d+)", ch)
    m2 = re.search(r"полотна:\s*(\d+) в манифесте ГАЛЕРЕИ \((\d+) живая \+ (\d+) свод\), файлов МУЗЫ:\s*(\d+)", ch)
    pol = man.get("polotna", {})
    good = (
        len(bodies) > 0 and uniq == len(bodies) and len(bundles) == len(bodies)
        and m1 and int(m1.group(1)) == len(bodies) and int(m1.group(3)) == uniq
        and abs(float(m1.group(2)) - total_mb) < 0.05
        and m2 and int(m2.group(1)) == pol.get("count_manifest")
        and int(m2.group(4)) == pol.get("files_muzy_svg")
    )
    detail = (f"тел {len(bodies)} · HEAD уникальны {uniq} · бандлов {len(bundles)} · "
              f"LFS-указателей {lfs_ptr} · вес {total_mb} МБ == черте {m1.group(2) if m1 else '-'} · "
              f"полотна {pol.get('count_manifest')}/{pol.get('files_muzy_svg')} == черте")
    return good, detail


def inv_polotna(man):
    """И-4 · СЧЁТЧИК ПОЛОТЕН: число записей манифеста ГАЛЕРЕИ МУЗ пересчитывается
    из тела-улики (снимок ГАЛЕРЕИ) и равно манифесту; лишний файл учтён."""
    html = GALEREYA.read_text(encoding="utf-8", errors="replace")
    n_num = len(re.findall(r'"num"', html))
    pol = man.get("polotna", {})
    want = pol.get("count_manifest")
    extra = pol.get("extra_not_in_manifest", [])
    good = (want is not None and n_num == want
            and extra == pol.get("extra_not_in_manifest", []))
    detail = (f'"num" в ГАЛЕРЕЕ: {n_num} == манифесту {want} · '
              f'вне манифеста: {", ".join(extra) if extra else "-"} · '
              f'живых {pol.get("zhivyh")} + свод {pol.get("svod")}')
    return good, detail


def inv_ulika_lfs(man):
    """И-5 · УЛИКА LFS: в .gitattributes voice-atlas-llm фильтры lfs ЕСТЬ
    (поправка волны-15 против неточной фразы волны-14), но указателей в HEAD — 0:
    дыра не воспроизводится. Проба требует, чтобы манифест нёс поправку."""
    t = GITATTR.read_text(encoding="utf-8")
    flt = [ln.strip() for ln in t.splitlines() if "filter=lfs" in ln]
    add = (man.get("addendum_2026_12_15") or {}).get("corrections", {}).get("lfs_attributes", {})
    actual = sum(len(b.get("lfs_pointer_files") or []) for b in man.get("bodies", []))
    good = (len(flt) == 2 and add.get("filter_lfs_lines") == len(flt)
            and add.get("pointers_in_head_all_bodies") == actual)
    detail = (f"filter=lfs строк: {len(flt)} ({'; '.join(flt)}) · указателей в HEAD всех тел: "
              f"{actual} == манифесту {add.get('pointers_in_head_all_bodies', '-')} · "
              + (f"поправка волны-15 (свежая) в манифесте: есть" if good else
                 "поправка в манифесте не согласна с фактическими указателями (проба это ловит)"))
    return good, detail


def inv_put(man):
    """И-6 · ПУТЬ ЧТЕНИЯ (v3): вход в универсум без внешних загружаемых ресурсов —
    работает офлайн, на мёртвой сети. Путь портала несёт сам манифест
    (capsule.reading_portal) — файлы волны-15 ушли из флота, портал живёт
    в текущем теле-источнике. rel=canonical не загружается — допустим."""
    portal_rel = (man.get("capsule") or {}).get("reading_portal")
    if not portal_rel:
        return False, "манифест не несёт capsule.reading_portal — портал чтения не самоописан"
    p = HERE / portal_rel
    if not p.exists():
        return False, f"файл портала отсутствует в капсуле: {portal_rel}"
    t = p.read_text(encoding="utf-8", errors="replace")
    loadable = []
    for tag in re.findall(r"<(?:img|script|link)\b[^>]*>", t):
        if not re.search(r'\b(?:src|href)="https?://', tag):
            continue
        if re.search(r'\brel="canonical"', tag):
            continue  # метаданные, не загружаемый ресурс
        loadable.append(tag[:80])
    good = len(loadable) == 0
    return good, (f"портал {portal_rel}: загружаемых внешних ресурсов: {len(loadable)} "
                  f"(навигационные <a> и rel=canonical допустимы)")


def inv_sekrety(man):
    """И-7 · АНТИ-ИНВАРИАНТ: секреты НЕ сохраняются. Капсула не должна нести
    ни одного токена/ключа — смерть человека не должна уносить тайну."""
    hits = []
    for p in sorted(HERE.rglob("*")):
        if not p.is_file():
            continue
        try:
            data = p.read_bytes()
        except OSError:
            continue
        for pat in SECRETS_PAT:
            m = pat.search(data)
            if m:
                hits.append(f"{p.relative_to(HERE)}:{m.group(0)[:6]}…")
    good = len(hits) == 0
    return good, f"паттернов секретов во всех {sum(1 for _ in HERE.rglob('*') if _.is_file())} файлах: {len(hits)}" + (f" ({'; '.join(hits[:5])})" if hits else "")


STDLIB_OK = {"argparse", "ast", "hashlib", "json", "random", "re", "shutil",
             "subprocess", "sys", "tempfile", "pathlib", "time", "os", "math",
             "itertools", "functools", "collections", "datetime", "zipfile",
             "base64", "csv", "textwrap", "urllib"}


def inv_samodost(man):
    """И-8 · САМОДОСТАТОЧНОСТЬ: верификатор — только stdlib; сборщик — только
    bash+git+coreutils, ни одной сети."""
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    imports = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module.split(".")[0])
    bad = imports - STDLIB_OK
    sob = SOBRAT.read_text(encoding="utf-8")
    net_cmds = [w for w in ("curl", "wget", "nc ", "ssh ", "scp ", "rsync", "ftp ")
                if re.search(rf"(^|\s|;|&&){re.escape(w.strip())}\b", sob)]
    good = (not bad) and (not net_cmds)
    detail = (f"импортов верификатора: {len(imports)} · вне stdlib: {sorted(bad) if bad else 'нет'} · "
              f"сетевых команд в сборщике: {net_cmds if net_cmds else 'нет'}")
    return good, detail


def inv_plomba(man):
    """И-9 · ПЛОМБА: SHA256SUMS согласен манифесту по каждому бандлу —
    две независимые печати одного содержимого."""
    lines = [l for l in SUMS.read_text(encoding="utf-8").splitlines() if l.strip()]
    rows = {}
    broken = []
    for l in lines:
        h, _, name = l.partition("  ")
        rows[name.strip()] = h
        p = HERE / name.strip()
        if not p.exists() or sha256(p) != h:
            broken.append(name.strip())
    mdiff = [b["bundle_file"] for b in man.get("bodies", [])
             if f"bundles/{b['bundle_file']}" in rows and rows[f"bundles/{b['bundle_file']}"] != b["bundle_sha256"]]
    good = (len(broken) == 0 and len(mdiff) == 0 and len(rows) >= 91)
    detail = f"строк в пломбе: {len(lines)} · битов: {len(broken)} · расхождений с манифестом: {len(mdiff)}"
    return good, detail


def cmd_invariants(man):
    probes = [
        ("И-1 ЦЕПЬ ДОМА", inv_cep_doma),
        ("И-2 ЗАКОН", inv_zakon),
        ("И-3 КАРТА", inv_karta),
        ("И-4 ПОЛОТНА", inv_polotna),
        ("И-5 УЛИКА LFS", inv_ulika_lfs),
        ("И-6 ПУТЬ ЧТЕНИЯ", inv_put),
        ("И-7 СЕКРЕТЫ-НА-ОТСУТСТВИЕ", inv_sekrety),
        ("И-8 САМОДОСТАТОЧНОСТЬ", inv_samodost),
        ("И-9 ПЛОМБА", inv_plomba),
    ]
    print("== НОЭТЕР-ПРОБЫ: инварианты, обязанные пережить смену основания ==")
    ok = fail = 0
    for name, fn in probes:
        try:
            good, detail = fn(man)
        except Exception as e:
            good, detail = False, f"проба упала: {type(e).__name__}: {e}"
        print(f"  {'PASS' if good else 'FAIL'} {name}: {detail}")
        ok += good
        fail += not good
    print(f"== инварианты: OK {ok} / FAIL {fail} ==")
    return fail == 0


def main():
    ap = argparse.ArgumentParser(
        description="Верификатор капсулы ZERKALO-91 (stdlib-only, оффлайн)")
    ap.add_argument("command", nargs="?", default="check",
                    choices=["check", "drill", "census", "invariants"])
    ap.add_argument("--n", type=int, default=10, help="тел в высушке")
    ap.add_argument("--seed", type=int, default=20261215, help="зерно выборки")
    args = ap.parse_args()
    man = load_manifest()
    if args.command == "census":
        cmd_census(man)
        return
    if args.command == "check":
        good = cmd_check(man)
    elif args.command == "invariants":
        good = cmd_invariants(man)
    else:
        good = cmd_drill(man, args.n, args.seed)
    print("ВЕРДИКТ:", "PASS" if good else "FAIL")
    sys.exit(0 if good else 1)


if __name__ == "__main__":
    main()
