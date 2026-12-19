<!--ФОРЖ:МУЗА:НАЧАЛО-->
<div align="center">
  <img src="https://cdn.jsdelivr.net/gh/rtynbirf/mirror-vault@main/repo-muse.svg" width="100%" alt="Муза mirror-vault: мастерская МУЗЕЙ · MUSEUM, кузня ПОЛИМАТ, раунд 12 · REVE=РЕВО" />
  <br/>
  <img src="https://cdn.jsdelivr.net/gh/rtynbirf/mirror-vault@main/forge-divider.svg" width="62%" alt="делитель мастерской МУЗЕЙ · MUSEUM" />
</div>
<!--ФОРЖ:МУЗА:КОНЕЦ-->

<!--ФОРЖ:ПАСПОРТ:НАЧАЛО-->
<div align="center">
  <img src="revo-page.svg" width="100%" alt="РЕВО-паспорт страницы mirror-vault в каноне ORNAMENTAL MYTHO-REALISM: орнаментальная решётка, медальон-миф, строение файлов, лексикон — по фактическому контенту" />
</div>

| ФАЙЛОВ | ПАПОК | КОММИТОВ | ОБНОВЛЕНО | РЕЛИЗОВ |
|---:|---:|---:|---|---:|
| 15 | 3 | 13 | 2026-12-02 | 1 |
<!--ФОРЖ:ПАСПОРТ:КОНЕЦ-->

# mirror-vault — зеркало-хранилище аккаунта rtynbirf

<p align="center"><img src="https://cdn.jsdelivr.net/gh/rtynbirf/mirror-vault@main/.github/social-preview.png" alt="mirror-vault" width="100%"></p>

Release **mirror-2026-12-01** = полный срез аккаунта от 2026-12-01 (88 тел, мета 458i/286pr/115rel).

## Сборка
1. Скачайте ВСЕ активы релиза в одну папку (12 файлов).
2. sha256sum -c SHA256SUMS-MIRROR.txt   # 9 частей OK
3. bash СОБРАТЬ-ЗЕРКАЛО.sh [папка]        # unzip всех, fsck singulyar, контрольный клон

## Состав частей
- mirror-part-S1..S4-singulyar — тяжёлое тело singulyar (2627 МБ, 403 коммита, HEAD bb20023392)
- mirror-part-S9 — скелет singulyar (HEAD/config/refs)
- rtynbirf-mirror-part-R1..R3 — остальные 87 тел + мета каждого
- rtynbirf-mirror-part-R4-singulyar-meta — мета singulyar

Восстановление тела: git clone rtynbirf-mirror/repos/<имя>.git

<!--ФОРЖ:ПОДВАЛ-->
