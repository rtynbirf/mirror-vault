# mirror-vault — зеркало-хранилище аккаунта rtynbirf

Release **mirror-2026-12-01** = полный срез аккаунта от 2026-12-01 (88 тел, мета 458i/286pr/115rel).

## Сборка
1. Скачайте ВСЕ активы релиза в одну папку (12 файлов).
2. sha256sum -c SHA256SUMS-MIRROR.txt   # 9 частей OK
3. bash SOBRAT-MIRROR.sh [папка]        # unzip всех, fsck singulyar, контрольный клон

## Состав частей
- mirror-part-S1..S4-singulyar — тяжёлое тело singulyar (2627 МБ, 2387 коммитов, HEAD a981d64)
- mirror-part-S9 — скелет singulyar (HEAD/config/refs)
- rtynbirf-mirror-part-R1..R3 — остальные 87 тел + мета каждого
- rtynbirf-mirror-part-R4-singulyar-meta — мета singulyar

Восстановление тела: git clone rtynbirf-mirror/repos/<имя>.git
