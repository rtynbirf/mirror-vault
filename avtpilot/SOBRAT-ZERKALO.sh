#!/usr/bin/env bash
# SOBRAT-ZERKALO.sh — холодное восстановление всех тел вселенной rtynbirf
# из капсулы ZERKALO-91 (2026-12-14). Только bash + git; сеть не нужна.
# Запуск из корня капсулы:  bash SOBRAT-ZERKALO.sh [папка-назначения]
set -euo pipefail
DEST="${1:-ВОССТАНОВЛЕНО-ZERKALO-91}"

echo "1/4 Пломба: sha256sum -c SHA256SUMS-ZERKALO.txt ..."
sha256sum -c SHA256SUMS-ZERKALO.txt

echo "2/4 Проверка каждого бандла (git bundle verify) и восстановление 91 тела..."
mkdir -p "$DEST/repos"
for b in bundles/*.bundle; do
  n="$(basename "$b" .bundle)"
  git bundle verify "$b" >/dev/null
  git clone --bare --quiet "$b" "$DEST/repos/$n.git"
  echo "   + $n"
done

echo "3/4 git fsck --full на всех телах..."
for g in "$DEST"/repos/*.git; do
  git -C "$g" fsck --full --no-progress >/dev/null
done
echo "   fsck чист на $(ls -d "$DEST"/repos/*.git | wc -l) телах"

echo "4/4 Сверка HEAD всех тел с манифестом..."
python3 - "$DEST" <<'EOF'
import json, subprocess, sys
from pathlib import Path
dest = Path(sys.argv[1]) / "repos"
man = json.loads(Path("manifest.json").read_text(encoding="utf-8"))
bad = 0
for b in man["bodies"]:
    head = subprocess.run(["git", "-C", str(dest / (b["name"] + ".git")),
                           "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    if head != b["head"]:
        print(f"   РАСХОД {b['name']}: {head} != {b['head']}")
        bad += 1
print(f"   сверено {len(man['bodies'])} тел, расхождений: {bad}")
sys.exit(1 if bad else 0)
EOF

echo "ГОТОВО: все тела лежат в $DEST/repos/<имя>.git (bare)"
echo "Рабочая копия:  git clone $DEST/repos/<имя>.git <папка>"
echo "Полная высушка: python3 verify.py drill --n 91 --seed 20261214"
