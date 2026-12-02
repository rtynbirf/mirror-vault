#!/usr/bin/env bash
# SOBRAT-MIRROR.sh — сборка полного зеркала аккаунта rtynbirf из частей (срез 2026-12-01).
# Запуск из папки со всеми скачанными частями:  bash SOBRAT-MIRROR.sh [папка-назначения]
set -euo pipefail
DEST="${1:-ЗЕРКАЛО-2026-12-01}"
mkdir -p "$DEST"
echo "1/4 Сверка контрольных сумм частей..."
sha256sum -c SHA256SUMS-MIRROR.txt
echo "2/4 Распаковка всех частей..."
for z in rtynbirf-mirror-part-*.zip mirror-part-*.zip; do
  echo "   $z"
  unzip -o "$z" -d "$DEST"
done
echo "3/4 Проверка тяжёлого тела singulyar (fsck)..."
mkdir -p "$DEST/rtynbirf-mirror/repos/singulyar.git/refs/heads" "$DEST/rtynbirf-mirror/repos/singulyar.git/refs/tags"
for g in "$DEST"/rtynbirf-mirror/repos/*.git; do
  mkdir -p "$g/refs/heads" "$g/refs/tags" "$g/objects/info"
done
git -C "$DEST/rtynbirf-mirror/repos/singulyar.git" fsck --full
echo "4/4 Контрольный клон singulyar..."
git clone --quiet "$DEST/rtynbirf-mirror/repos/singulyar.git" "$DEST/control-clone"
echo "   HEAD: $(git -C "$DEST/control-clone" rev-parse HEAD)"
rm -rf "$DEST/control-clone"
echo "ГОТОВО: зеркало лежит в $DEST/rtynbirf-mirror/"
echo "Тело:  git clone $DEST/rtynbirf-mirror/repos/<имя>.git <рабочая-копия>"
