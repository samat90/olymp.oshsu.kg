# «Код Вселенной»: источники данных и текстур

Файлы `resources/games/cosmos/data/*` (кроме `texts.json`) и `resources/games/cosmos/tex/*` собирает
скрипт `scripts/content/cosmos/build_data.py`. Ниже — каждый источник, его автор и лицензия.
Дата загрузки всех источников: 24 декабря 2026 года; снимки галактик (`tex/gal_*.webp`) взяты 30 декабря 2026
года вручную, скрипт их не собирает.

## Данные

| Что | Откуда | Автор | Лицензия | Файлы |
|---|---|---|---|---|
| Звёздный каталог HYG v4.1 (Hipparcos, Yale, Gliese) | https://raw.githubusercontent.com/astronexus/HYG-Database/main/hyg/CURRENT/hygdata_v41.csv | David Nash (astronexus) | CC BY-SA 4.0 | `stars.bin`, `stars.idx.json`, `near.json`, координаты в `exoplanets.json` |
| Линии созвездий, латинские названия, русские имена звёзд | https://github.com/ofrohn/d3-celestial (`data/constellations.lines.json`, `constellations.json`, `starnames.json`) | Olaf Frohn | BSD 3-Clause | `constellations.json`, часть имён в `stars.idx.json` и `near.json` |
| Open Exoplanet Catalogue | https://raw.githubusercontent.com/OpenExoplanetCatalogue/oec_gzip/master/systems.xml.gz | Hanno Rein и участники OEC | MIT | `exoplanets.json` |
| Орбиты малых тел: 3 339 тел пояса астероидов, групп Хильды, троянцев Юпитера, кентавров и пояса Койпера; элементы Цереры, Весты, Паллады, Гигеи, Эриды, Хаумеа, Макемаке, Седны и комет | NASA/JPL Small-Body Database в виде таблиц npm-пакета `@johnmorrisdotca/wakusei-planets` 1.5.2 (https://registry.npmjs.org/@johnmorrisdotca/wakusei-planets/-/wakusei-planets-1.5.2.tgz, файлы `dist/belts/data.js`, `dist/data/*.js`) | NASA/JPL-Caltech; пакет — John Morris | данные NASA/JPL — общественное достояние; код пакета MIT | `small.bin` (первые 3 339 тел), `small.json` |
| Элементы орбиты Плутона | JPL, «Keplerian Elements for Approximate Positions of the Major Planets» (E. M. Standish), значения перенесены вручную | NASA/JPL-Caltech | общественное достояние | `small.json` |
| Шаровые скопления | каталог W. E. Harris (1996, редакция 2010): l, b, расстояние от Солнца | W. E. Harris | факты, перенесены вручную | `clusters.json` |
| Местная группа галактик | A. W. McConnachie (2012), AJ 144, 4, и более поздние публикации об открытых карликах: RA, Dec, расстояние, Mv | A. W. McConnachie и др. | факты, перенесены вручную | `localgroup.json` |
| Туманности и рассеянные скопления | опубликованные галактические координаты и расстояния | — | факты, перенесены вручную | `nebulae.json` |
| Скопления, сверхскопления, стены, войды | опубликованные направления и расстояния (округлённые) | — | факты, перенесены вручную | `superclusters.json` |
| Спутники планет | NASA/JPL «Planetary Satellite Mean Elements» и «Planetary Satellite Physical Parameters» | NASA/JPL-Caltech | общественное достояние | `moons.json` |

## Текстуры

| Файл | Источник | Автор | Лицензия | Что сделано |
|---|---|---|---|---|
| `sun.webp` | https://raw.githubusercontent.com/johnmorrisdotca/wakusei-planets/main/textures/sun-2048.webp (карта 2k_sun) | Solar System Scope | CC BY 4.0 | перекодировано в WebP |
| `mercury.webp` | там же, `mercury-2048.webp` (карта 8k_mercury) | Shady Tex, Solar System Scope | CC BY 4.0 | перекодировано |
| `earth_day.webp` | npm `earth-visualization` 1.1.0, `dist/textures/earth_color_4096x2048.jpg` (Blue Marble) | NASA Earth Observatory | общественное достояние (пакет — MIT) | уменьшено до 2048×1024 |
| `earth_clouds.webp` | там же, `earth_clouds_4096x2048.jpg` | NASA | общественное достояние | уменьшено, оттенки серого |
| `earth_night.webp` | там же, `earth_nightlights_2048x1024.jpg` | NASA | общественное достояние | яркость поднята, тёплый оттенок |
| `earth_spec.webp` | там же, `specular_map_2048x1024.jpg` (маска океана) | NASA | общественное достояние | уменьшено до 1024×512 |
| `earth_normal.webp` | там же, `topography_2048x1024.png` | NASA | общественное достояние | карта нормалей по рельефу, 1024×512 |
| `moon.webp` | wakusei-planets, `moon-2048.webp` (CGI Moon Kit, LRO WAC) | NASA Scientific Visualization Studio (Ernie Wright, Noah Petro), LROC | общественное достояние | перекодировано |
| `mars.webp` | wakusei-planets, `mars-2048.webp` (Viking MDIM 2.1) | NASA/JPL/USGS | общественное достояние | перекодировано |
| `jupiter.webp` | wakusei-planets, `jupiter-2048.webp` (Cassini, PIA07782) | NASA/JPL/Space Science Institute | общественное достояние | перекодировано |
| `saturn.webp` | wakusei-planets, `saturn-2048.webp` (карта 2k_saturn, полярные шапки Nestaeric) | Solar System Scope; Nestaeric | CC BY 4.0 | перекодировано |
| `saturn_ring.webp` | wakusei-planets, `saturn-ring-2048.webp` (Cassini, PIA07874) | NASA/JPL/Space Science Institute | общественное достояние | полоса 1024×64 RGBA; радиус от 74 794 км (левый край) до 137 035 км (правый край) |
| `neptune.webp` | wakusei-planets, `neptune-2048.webp` (карта 2k_neptune) | Solar System Scope | CC BY 4.0 | перекодировано |
| `ceres.webp` | wakusei-planets, `ceres-2048.webp` (Dawn FC2) | NASA/JPL-Caltech/UCLA/MPS/DLR/IDA | общественное достояние | 1024×512 |
| `pluto.webp` | npm `astraeus-data` 0.15.1, `src/textures/pluto-4k.jpg` (New Horizons, PIA11707) | NASA/JHUAPL/SwRI | общественное достояние | 2048×1024; неосвещённый при пролёте юг закрашен ровным тоном соседней поверхности |
| `sky.webp` | npm `astraeus-data` 0.15.1, `src/textures/milky-way.jpg` — «Milky Way 360 equirectangular rendering with foreground stars removed» (Wikimedia Commons) | Kevinmloch (bsrender) по данным Gaia EDR3, ESA/Gaia/DPAC | CC BY-SA 4.0 | 4096×2048 в галактических координатах, затемнено; производная работа распространяется на тех же условиях CC BY-SA 4.0 |
| `gal_m104.webp` | Сомбреро (M104), Hubble ACS 2003 — https://science.nasa.gov/mission/hubble/ (галерея снимков Хаббла) | NASA and The Hubble Heritage Team (STScI/AURA) | общественное достояние (снимки NASA/STScI) | фон вычтен, звёзды переднего плана на тёмном небе убраны, повёрнуто под ориентацию модели, края растушёваны, ≤1024 px |
| `gal_m51.webp` | Водоворот (M51), Hubble ACS 2005 (STScI-PRC05-12a) — https://science.nasa.gov/mission/hubble/ (галерея снимков Хаббла) | NASA, ESA, S. Beckwith (STScI), and The Hubble Heritage Team (STScI/AURA) | общественное достояние (снимки NASA/STScI) | фон вычтен, звёзды переднего плана на тёмном небе убраны, повёрнуто под ориентацию модели, края растушёваны, ≤1024 px |
| `gal_m81.webp` | M81, Hubble ACS 2007 — https://assets.science.nasa.gov/content/dam/science/missions/hubble/releases/2007/05/STScI-01EVVJ5CSW83EJHQACVP4N6WEJ.tif/jcr:content/renditions/1280x860.jpg | NASA, ESA, and The Hubble Heritage Team (STScI/AURA) | общественное достояние (снимки NASA/STScI) | фон вычтен, звёзды переднего плана на тёмном небе убраны, повёрнуто под ориентацию модели, края растушёваны, ≤1024 px |
| `gal_m82.webp` | M82, Hubble ACS 2006 — https://assets.science.nasa.gov/content/dam/science/missions/hubble/releases/2006/04/STScI-01EVT7HE06JYZXT30NQ0GVQ6DR.tif/jcr:content/renditions/1280x997.jpg | NASA, ESA, and The Hubble Heritage Team (STScI/AURA) | общественное достояние (снимки NASA/STScI) | фон вычтен, звёзды переднего плана на тёмном небе убраны, повёрнуто под ориентацию модели, края растушёваны, ≤1024 px |
| `gal_n1300.webp` | NGC 1300, Hubble ACS 2005 — https://assets.science.nasa.gov/content/dam/science/missions/hubble/releases/2005/01/STScI-01EVT8DP1YM9FYPF0Y33VY7ANB.tif/jcr:content/renditions/6637x3787.jpg | NASA, ESA, and The Hubble Heritage Team (STScI/AURA); P. Knezek (WIYN) | общественное достояние (снимки NASA/STScI) | фон вычтен, звёзды переднего плана на тёмном небе убраны, повёрнуто под ориентацию модели, края растушёваны, ≤1024 px |
| `gal_m87.webp` | M87, Hubble ACS 2008 — https://assets.science.nasa.gov/content/dam/science/missions/hubble/releases/2008/08/STScI-01EVVDKPA656K1T9ADYWHHFHQQ.tif/jcr:content/renditions/1280x1267.jpg | NASA, ESA, and the Hubble Heritage Team (STScI/AURA); P. Cote, E. Baltz | общественное достояние (снимки NASA/STScI) | фон вычтен, звёзды переднего плана на тёмном небе убраны, повёрнуто под ориентацию модели, края растушёваны, ≤1024 px |
| `gal_m31.webp` | Андромеда (M31), ультрафиолетовая мозаика Swift UVOT 2008 — https://science.nasa.gov/wp-content/uploads/2023/06/m31-uv-jpg.webp (страница NASA SVS 10485) | NASA/Swift/Stefan Immler (GSFC) and Erin Grand (UMCP) | общественное достояние (снимки NASA) | фон вычтен, звёзды переднего плана на тёмном небе убраны, края растушёваны, 1024 px |
| `venus.webp`, `uranus.webp`, `cmb.webp` | собственная работа (`textures.py`) | авторы игры | как код репозитория | процедурные карты, см. ниже |

Атрибуция для показа в игре: «Звёзды: HYG Database (D. Nash), CC BY-SA 4.0. Млечный Путь: Kevinmloch, Gaia
EDR3 (ESA/Gaia/DPAC), CC BY-SA 4.0. Карты Солнца, Меркурия, Сатурна и Нептуна: Solar System Scope, CC BY 4.0.
Остальные карты и орбиты: NASA/JPL, NASA/JHUAPL/SwRI, USGS. Снимки галактик: NASA, ESA, Hubble Heritage
(STScI/AURA), NASA/Swift».

## Что смоделировано

- `small.bin`: тела с номерами 3 339 и далее (группа `model` в `small.json`, 4 000 тел) — модель слабых
  астероидов главного пояса: орбиты получены малым разбросом вокруг реальных орбит из каталога, люки Кирквуда
  (4:1, 3:1, 5:2, 7:3, 2:1) вырезаны, абсолютные величины H 13–16,5. Фиксированное зерно.
- `stars.bin`: 851 звезда ярче 7,5m, у которой в HYG нет параллакса, поставлена на расстояние по спектральному
  классу (фотометрический параллакс), её собственное движение принято нулевым. В `near.json` их нет.
- `exoplanets.json`: если радиус планеты не измерен (нет транзита), поле `r` оценено по массе.
- `venus.webp`: облачный слой Венеры — процедурная карта (зональные полосы, тёмная Y-структура, полярные
  воротники); свободной карты облаков в видимом свете нет.
- `uranus.webp`: процедурная карта (мягкие полосы, светлая полярная шапка).
- `cmb.webp`: модель реликтового излучения — гауссово поле с пятнами градусного масштаба, не карта Planck.
- `pluto.webp`: южная треть, не освещённая при пролёте New Horizons, — ровная заливка, не съёмка.
- `galaxies.bin` (обзор 2MRS) не собран: копии каталога на доступных ресурсах не нашлось, выдумывать галактики
  не стали.
