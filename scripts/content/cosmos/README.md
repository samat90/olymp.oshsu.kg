# Данные и текстуры игры «Код Вселенной»

Скрипт собирает все файлы `resources/games/cosmos/data/*` (кроме `texts.json`) и
`resources/games/cosmos/tex/*.webp` из открытых источников. Источники и лицензии —
в `docs/COSMOS-LICENSES.md`.

```bash
python scripts/content/cosmos/build_data.py            # всё
python scripts/content/cosmos/build_data.py --only stars,exo
```

Части: `stars` — звёзды HYG v4.1 (`stars.bin`, `stars.idx.json`, `near.json`) и
фигуры созвездий; `deep` — шаровые скопления, туманности, Местная группа,
сверхскопления, спутники планет; `small` — малые тела (`small.bin`, `small.json`);
`exo` — экзопланеты в радиусе 100 св. лет; `tex` — текстуры.

Загрузки кешируются в `$COSMOS_CACHE` (по умолчанию `../cosmos_cache` рядом с
репозиторием) и в репозиторий не попадают. Нужны numpy и Pillow. Повторный запуск
даёт те же байты: случайные части используют фиксированные зёрна.

Модули: `stars.py`, `deep.py` (списки с опубликованными координатами), `small.py`,
`exo.py`, `textures.py`, `names.py` (русские и кыргызские названия), `sources.py`.
