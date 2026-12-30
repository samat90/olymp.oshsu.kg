"""Missions of levels 4-6: the Milky Way, the Local Group, the cosmic web."""
import random

from .make import mission


def hubble_table(h0, seed, count=12):
    """Distances (Mpc) and speeds (km/s) of galaxies: v = H0 * d with scatter, as in a real survey."""
    rnd = random.Random(seed)
    rows = []
    for i in range(count):
        d = round(5 + i * 10 + rnd.uniform(0, 8), 1)
        rows.append([d, round(h0 * d + rnd.uniform(-400, 400))])
    return rows


def densest(points, cell):
    counts = {}
    for x, y, z in points:
        key = (int(x // cell), int(y // cell), int(z // cell))
        counts[key] = counts.get(key, 0) + 1
    best = max(counts.values())
    return [key for key in counts if counts[key] == best]


def web_points(seed, centers, cell=20):
    """Galaxies (Mly) of a cube 200 Mly wide: a smooth background and a few clusters; the densest cell is one."""
    while True:
        rnd = random.Random(seed)
        points = [[round(rnd.uniform(-100, 100), 1) for k in range(3)] for i in range(250)]
        for center, count in centers:
            for i in range(count):
                points.append([round(min(99.9, max(-100, c + rnd.gauss(0, 4))), 1) for c in center])
        rnd.shuffle(points)
        if len(densest(points, cell)) == 1:
            return points
        seed += 1000


def empty_squares(points, cell=20, cells=10):
    grid = [[0] * cells for i in range(cells)]
    for x, y in points:
        grid[int(x // cell)][int(y // cell)] += 1
    for k in range(cells, 0, -1):
        found = []
        for i in range(cells - k + 1):
            for j in range(cells - k + 1):
                if all(grid[i + a][j + b] == 0 for a in range(k) for b in range(k)):
                    found.append((i, j))
        if found:
            return k, found
    return 0, []


def void_points(seed, corner, size, count=170):
    """Galaxies (Mly) of a square 200 Mly wide with one empty square of size x size cells at the corner cell."""
    while True:
        rnd = random.Random(seed)
        points = []
        while len(points) < count:
            x, y = rnd.uniform(0, 199.9), rnd.uniform(0, 199.9)
            if corner[0] * 20 <= x < (corner[0] + size) * 20 and corner[1] * 20 <= y < (corner[1] + size) * 20:
                continue
            points.append([round(x, 1), round(y, 1)])
        k, found = empty_squares(points)
        if k == size and len(found) == 1:
            return points
        seed += 1000


SURVEY = [
    ['Virgo', 0.00428, 283.8, 74.5], ['Fornax', 0.0046, 236.7, -53.6], ['Centaurus', 0.0114, 302.4, 21.6],
    ['Hydra', 0.0126, 269.6, 26.5], ['Norma', 0.0157, 325.3, -7.3], ['Perseus', 0.0179, 150.6, -13.3],
    ['Coma', 0.0231, 58.1, 88.0], ['Hercules', 0.0371, 31.6, 44.5], ['Shapley', 0.048, 312.0, 30.7],
    ['Abell 2029', 0.0773, 6.5, 50.5],
]

MISSIONS = [
    # ------------------------------------------------------------------ 4. The Milky Way
    mission(
        '4-1', ('Рукав', 'Жең'),
        ('Рукава галактик похожи на логарифмическую спираль r = 12000 · e^(k·t), где k = tan(pitch), pitch — угол '
         'закрутки в градусах (переменная задана). Нарисуй два рукава: для каждого arm (0 и 1) собери список '
         'точек для i от 0 до 125, где t = i · 0.05, угол = t + arm · π, точка (r · cos угла, r · sin угла), и '
         'нарисуй его: path(points, color="lightblue").',
         'Галактикалардын жеңдери логарифмдик спиралга окшош: r = 12000 · e^(k·t), мында k = tan(pitch), pitch — '
         'градус менен ийрилүү бурчу (өзгөрмө берилген). Эки жең тарт: ар бир arm үчүн (0 жана 1) i 0дон 125ке '
         'чейин чекиттердин тизмесин чогулт, мында t = i · 0.05, бурч = t + arm · π, чекит (r · cos бурч, '
         'r · sin бурч), анан аны тарт: path(points, color="lightblue").'),
        [('Экспонента и тангенс: math.exp(x), math.tan(math.radians(pitch)).',
          'Экспонента жана тангенс: math.exp(x), math.tan(math.radians(pitch)).'),
         ('Точку добавляют кортежем: points.append((x, y)).', 'Чекит кортеж менен кошулат: points.append((x, y)).'),
         ('126 точек: for i in range(126).', '126 чекит: for i in range(126).')],
        '''
import math
k = math.tan(math.radians(pitch))
for arm in range(2):
    points = []
    for i in range(126):
        t = i * 0.05
        r = 12000 * math.exp(k * t)
        a = t + arm * math.pi
        points.append((r * math.cos(a), r * math.sin(a)))
    path(points, color="lightblue")
''',
        ['drawing'],
        scene={'focus': 'Milky Way', 'vars': {'pitch': 12}},
        variants=[{}, {'vars': {'pitch': 15}}, {'vars': {'pitch': 9}}],
        start='import math\n', require=['for', 'list']),

    mission(
        '4-2', ('Галактический год', 'Галактикалык жыл'),
        ('Солнце летит вокруг центра Галактики по кругу радиусом R св. лет со скоростью v км/с (переменные '
         'заданы). Длина круга 2πR, в км — 2πR · LY. Найди время одного оборота в годах (секунды / DAY / YEAR). '
         'Выведи его в миллионах лет, округлив до целого, и сколько оборотов Солнце сделало за свои 4.6 млрд лет '
         '(с одним знаком).',
         'Күн Галактиканын борборун R жарык жылы радиустагы тегерек боюнча v км/с ылдамдык менен айланат '
         '(өзгөрмөлөр берилген). Тегеректин узундугу 2πR, км менен — 2πR · LY. Бир айлануунун убактысын жылдар '
         'менен тап (секунддар / DAY / YEAR). Аны миллион жыл менен бүтүн санга чейин тегеректеп чыгар жана Күн '
         'өзүнүн 4.6 млрд жылында канча айланганын (бир белги менен) чыгар.'),
        [('Число π: math.pi.', 'π саны: math.pi.'),
         ('4.6 млрд лет в Python: 4.6e9.', '4.6 млрд жыл Pythonдо: 4.6e9.')],
        '''
import math
T = 2 * math.pi * R * LY / v / DAY / YEAR
print(round(T / 1e6), round(4.6e9 / T, 1))
''',
        ['numbers'],
        scene={'focus': 'Milky Way', 'vars': {'R': 26000, 'v': 230}},
        variants=[{}, {'vars': {'R': 27000, 'v': 220}}, {'vars': {'R': 25000, 'v': 250}}],
        start='import math\n', tol=0.006),

    mission(
        '4-3', ('Где центр', 'Борбор кайда'),
        ('Так Шепли в 1918 году нашёл центр Галактики: шаровые скопления собраны вокруг него. Солнце — в точке '
         'sun = (−26000, 0, 65). Возьми скопления из bodies("cluster") ближе limit св. лет к Солнцу (c.distance), '
         'запиши для каждого кортеж (c.x − sun[0], c.y − sun[1], c.z − sun[2]) — где оно от Солнца — и найди '
         'среднее по x, y и z через sum. Выведи число скоплений, расстояние от Солнца до среднего (целым) и '
         'направление math.degrees(math.atan2(y, x)) с одним знаком. Отметь центр: '
         'point(x + sun[0], y + sun[1], z + sun[2], color="red").',
         'Шепли 1918-жылы Галактиканын борборун ушундай тапкан: шар сымал топтор анын айланасына чогулган. '
         'Күн — sun = (−26000, 0, 65) чекитинде. bodies("cluster") дан Күнгө limit жарык жылынан жакын '
         'топторду ал (c.distance), ар бири үчүн (c.x − sun[0], c.y − sun[1], c.z − sun[2]) кортежин жаз — ал '
         'Күндөн кайда — да, sum аркылуу x, y жана z боюнча орточону тап. Топтордун санын, Күндөн орточого '
         'чейинки аралыкты (бүтүн) жана math.degrees(math.atan2(y, x)) багытын бир белги менен чыгар. '
         'Борборду белгиле: point(x + sun[0], y + sun[1], z + sun[2], color="red").'),
        [('Среднее по x: sum([p[0] for p in points]) / len(points).',
          'x боюнча орточо: sum([p[0] for p in points]) / len(points).'),
         ('Кортеж пишут в скобках: (a, b, c), элемент — p[0].', 'Кортеж кашаада жазылат: (a, b, c), элемент — p[0].')],
        '''
import math
sun = (-26000, 0, 65)
points = []
for c in bodies("cluster"):
    if c.distance <= limit:
        points.append((c.x - sun[0], c.y - sun[1], c.z - sun[2]))
n = len(points)
x = sum([p[0] for p in points]) / n
y = sum([p[1] for p in points]) / n
z = sum([p[2] for p in points]) / n
print(n, round(math.sqrt(x * x + y * y + z * z)), round(math.degrees(math.atan2(y, x)), 1))
point(x + sun[0], y + sun[1], z + sun[2], color="red")
''',
        ['numbers', 'drawing'],
        scene={'focus': 'Milky Way', 'vars': {'limit': 200000}},
        variants=[{}, {'vars': {'limit': 30000}}, {'vars': {'limit': 60000}}],
        start='import math\n', require=['tuple', 'list'], tol=0.003),

    mission(
        '4-4', ('Своя галактика', 'Өз галактикам'),
        ('Собери галактику из 2000 звёзд. Функция bar_star() ставит жёлтую звезду бара: x = (random.random() − '
         '0.5) · 16000, y = (random.random() − 0.5) · 4000. Функция arm_star(arm) ставит голубую (lightblue) '
         'звезду рукава: t = random.random() · 2π, r = 8000 · e^(0.25·t) + (random.random() − 0.5) · 3000, '
         'угол = t + arm · π, точка (r · cos угла, r · sin угла). Поставь 400 звёзд бара и 1600 звёзд рукавов, '
         'поровну в оба рукава (arm = i % 2).',
         '2000 жылдыздан галактика курап чык. bar_star() функциясы бардын сары жылдызын коёт: '
         'x = (random.random() − 0.5) · 16000, y = (random.random() − 0.5) · 4000. arm_star(arm) функциясы '
         'жеңдин көгүш (lightblue) жылдызын коёт: t = random.random() · 2π, r = 8000 · e^(0.25·t) + '
         '(random.random() − 0.5) · 3000, бурч = t + arm · π, чекит (r · cos бурч, r · sin бурч). Бардын 400 '
         'жылдызын жана жеңдердин 1600 жылдызын кой, эки жеңге тең (arm = i % 2).'),
        [('import random и import math в начале.', 'Башында import random жана import math.'),
         ('Звезда — это point(x, y, color="yellow").', 'Жылдыз — бул point(x, y, color="yellow").'),
         ('Случайные числа каждый раз другие, поэтому сравнивается форма, а не точки.',
          'Кокус сандар ар дайым башка, ошондуктан чекиттер эмес, форма салыштырылат.')],
        '''
import math
import random


def bar_star():
    x = (random.random() - 0.5) * 16000
    y = (random.random() - 0.5) * 4000
    point(x, y, color="yellow")


def arm_star(arm):
    t = random.random() * 2 * math.pi
    r = 8000 * math.exp(0.25 * t) + (random.random() - 0.5) * 3000
    a = t + arm * math.pi
    point(r * math.cos(a), r * math.sin(a), color="lightblue")


for i in range(400):
    bar_star()
for i in range(1600):
    arm_star(i % 2)
''',
        ['shape'],
        scene={'focus': 'Milky Way'},
        start='import math\nimport random\n', require=['def'], steps=60000),

    mission(
        '4-5', ('Плотность', 'Тыгыздык'),
        ('Сколько звёзд в шаре радиусом radius св. лет вокруг Солнца (переменная задана)? Отбери из '
         'bodies("star") звёзды с distance ≤ radius генератором списка, посчитай объём шара 4/3 · π · radius³ и '
         'выведи число звёзд и плотность — звёзд на кубический световой год, с четырьмя знаками.',
         'Күндүн айланасындагы radius жарык жылы радиустагы шарда канча жылдыз бар (өзгөрмө берилген)? '
         'bodies("star") дан distance ≤ radius болгон жылдыздарды тизме генератору менен тандап ал, шардын '
         'көлөмүн 4/3 · π · radius³ эсепте да, жылдыздардын санын жана тыгыздыкты — бир куб жарык жылындагы '
         'жылдыздар, төрт белги менен чыгар.'),
        [('Фильтр: [s for s in bodies("star") if s.distance <= radius].',
          'Чыпка: [s for s in bodies("star") if s.distance <= radius].'),
         ('Количество — len(список).', 'Саны — len(тизме).')],
        '''
import math
near = [s for s in bodies("star") if s.distance <= radius]
volume = 4 / 3 * math.pi * radius ** 3
print(len(near), round(len(near) / volume, 4))
''',
        ['numbers'],
        scene={'focus': 'Sun', 'vars': {'radius': 10}},
        variants=[{}, {'vars': {'radius': 15}}, {'vars': {'radius': 20}}],
        start='import math\n', require=['comprehension'], steps=30000),

    # ------------------------------------------------------------------ 5. The Local Group
    mission(
        '5-1', ('Соседи', 'Кошуналар'),
        ('Собери словарь near: имя галактики → расстояние в миллионах св. лет для всех галактик из '
         'bodies("galaxy"), кроме самого Млечного Пути ("Milky Way"). Отсортируй имена по расстоянию и выведи n '
         'ближайших (переменная задана): имя и расстояние с тремя знаками. Последней строкой выведи, сколько '
         'галактик ближе 0.5 млн св. лет — это спутники Млечного Пути.',
         'bodies("galaxy") дагы Саманчынын жолунан ("Milky Way") башка бардык галактикалар үчүн near сөздүгүн '
         'түз: галактиканын аты → миллион жарык жылы менен аралык. Аттарды аралык боюнча иретте да, эң жакын '
         'n галактиканы (өзгөрмө берилген) чыгар: аты жана аралык үч белги менен. Акыркы сапка 0.5 млн жарык '
         'жылынан жакын канча галактика бар экенин чыгар — булар Саманчынын жолунун жандоочтору.'),
        [('Сортировка ключей словаря по значению: sorted(near, key=lambda name: near[name]).',
          'Сөздүктүн ачкычтарын маанисы боюнча иреттөө: sorted(near, key=lambda name: near[name]).'),
         ('Миллионы: g.distance / 1e6.', 'Миллиондор: g.distance / 1e6.')],
        '''
near = {}
for g in bodies("galaxy"):
    if g.name != "Milky Way":
        near[g.name] = g.distance / 1e6
names = sorted(near, key=lambda name: near[name])
for name in names[:n]:
    print(name, round(near[name], 3))
print(len([name for name in near if near[name] < 0.5]))
''',
        ['output'],
        scene={'focus': 'Milky Way', 'vars': {'n': 10}},
        variants=[{}, {'vars': {'n': 15}}],
        require=['dict', 'lambda']),

    mission(
        '5-2', ('Столкновение', 'Кагылышуу'),
        ('Галактика Андромеды летит к нам. Пусть она сближается с постоянной скоростью v км/с (переменная '
         'задана). Расстояние до неё — body("Andromeda").distance св. лет, в км — умножь на LY. Выведи расстояние '
         'в миллионах св. лет с двумя знаками и через сколько миллиардов лет галактики встретятся, с одним знаком '
         '(секунды / DAY / YEAR / 1e9).',
         'Андромеда галактикасы бизди көздөй учуп келет. Ал v км/с туруктуу ылдамдык менен жакындасын '
         '(өзгөрмө берилген). Ага чейинки аралык — body("Andromeda").distance жарык жылы, км менен — LY ге '
         'көбөйт. Аралыкты миллион жарык жылы менен эки белги менен жана галактикалар канча миллиард жылдан '
         'кийин жолугаарын бир белги менен чыгар (секунддар / DAY / YEAR / 1e9).'),
        [('Время = путь / скорость.', 'Убакыт = жол / ылдамдык.'),
         ('Миллион — 1e6, миллиард — 1e9.', 'Миллион — 1e6, миллиард — 1e9.')],
        '''
d = body("Andromeda").distance
t = d * LY / v / DAY / YEAR
print(round(d / 1e6, 2), round(t / 1e9, 1))
''',
        ['numbers'],
        scene={'focus': 'Andromeda Galaxy', 'vars': {'v': 110}},
        variants=[{}, {'vars': {'v': 120}}, {'vars': {'v': 300}}],
        tol=0.01),

    mission(
        '5-3', ('Карлики', 'Эргежээлдер'),
        ('Каких галактик в Местной группе больше? Собери список типов всех галактик из bodies("galaxy") '
         '(g.type), сделай из него множество set и для каждого типа по алфавиту выведи тип и сколько раз он '
         'встречается в списке. Последней строкой выведи, сколько галактик карликовые — их тип начинается '
         'с буквы "d".',
         'Жергиликтүү топто кайсы галактикалар көп? bodies("galaxy") дагы бардык галактикалардын түрлөрүнүн '
         '(g.type) тизмесин чогулт, андан set көптүгүн жаса да, ар бир түр үчүн алфавит боюнча түрдү жана ал '
         'тизмеде канча жолу кездешерин чыгар. Акыркы сапка канча галактика эргежээл экенин чыгар — алардын түрү '
         '"d" тамгасы менен башталат.'),
        [('Сколько раз элемент в списке: types.count(t).', 'Элемент тизмеде канча жолу: types.count(t).'),
         ('Начало строки: t.startswith("d").', 'Саптын башы: t.startswith("d").')],
        '''
types = [g.type for g in bodies("galaxy")]
for t in sorted(set(types)):
    print(t, types.count(t))
print(len([t for t in types if t.startswith("d")]))
''',
        ['output'],
        scene={'focus': 'Milky Way'},
        require=['set']),

    mission(
        '5-4', ('Танец галактик', 'Галактикалардын бийи'),
        ('Смоделируй встречу Млечного Пути и Андромеды. Напиши класс Galaxy: __init__(self, name, mass, x, y, vx, '
         'vy) запоминает name и добавляет тело в модель: add_body(name, mass, x, y, vx, vy); метод where() '
         'возвращает (b.x, b.y), где b = body(self.name). Масса каждой — 1.5e12 · M_SUN, Млечный Путь в (0, 0) '
         'стоит, Андромеда в (2.5e6 · LY, 0) летит со скоростью (−110, side) км/с, side задано. Сделай 40 шагов '
         'simulate(2.5e8 · YEAR) и после каждого считай расстояние между ними. Выведи самое маленькое расстояние в '
         'тысячах св. лет (км / LY / 1000) целым и номер шага, на котором оно было (от 1).',
         'Саманчынын жолу менен Андромеданын жолугушуусун модельде. Galaxy классын жаз: __init__(self, name, '
         'mass, x, y, vx, vy) name ди эстеп калат жана моделге тело кошот: add_body(name, mass, x, y, vx, vy); '
         'where() методу (b.x, b.y) кайтарат, мында b = body(self.name). Ар биринин массасы — 1.5e12 · M_SUN, '
         'Саманчынын жолу (0, 0) чекитинде турат, Андромеда (2.5e6 · LY, 0) чекитинен (−110, side) км/с '
         'ылдамдык менен учат, side берилген. simulate(2.5e8 · YEAR) менен 40 кадам жаса да, ар биринен кийин '
         'алардын ортосундагы аралыкты эсепте. Эң кичине аралыкты миң жарык жылы менен (км / LY / 1000) бүтүн '
         'жана ал болгон кадамдын номерин (1ден) чыгар.'),
        [('В __init__ сохрани имя: self.name = name.', '__init__ те атын сакта: self.name = name.'),
         ('Метод может вернуть два числа: return b.x, b.y, а взять так: x1, y1 = mw.where().',
          'Метод эки сан кайтара алат: return b.x, b.y, ал эми мындай алынат: x1, y1 = mw.where().'),
         ('Время в simulate — в сутках, поэтому годы умножают на YEAR.',
          'simulate те убакыт суткалар менен, ошондуктан жылдар YEAR ге көбөйтүлөт.')],
        '''
import math


class Galaxy:
    def __init__(self, name, mass, x, y, vx, vy):
        self.name = name
        add_body(name, mass, x, y, vx, vy)

    def where(self):
        b = body(self.name)
        return b.x, b.y


mw = Galaxy("Milky Way", 1.5e12 * M_SUN, 0, 0, 0, 0)
m31 = Galaxy("Andromeda", 1.5e12 * M_SUN, 2.5e6 * LY, 0, -110, side)
best = 1e30
when = 0
for i in range(40):
    simulate(2.5e8 * YEAR)
    x1, y1 = mw.where()
    x2, y2 = m31.where()
    d = math.sqrt((x2 - x1) ** 2 + (y2 - y1) ** 2)
    if d < best:
        best = d
        when = i + 1
print(round(best / LY / 1000), when)
''',
        ['numbers', 'orbit'],
        scene={'focus': 'Milky Way', 'vars': {'side': 30}},
        variants=[{}, {'vars': {'side': 60}}, {'vars': {'side': 15}}],
        require=['class'], start='import math\n', tol=0.02),

    mission(
        '5-5', ('Масштаб группы', 'Топтун масштабы'),
        ('Сколько Млечных Путей поместится до других галактик? Диаметр Млечного Пути — 2 · body("Milky '
         'Way").radius. Для каждой галактики из списка names выведи имя и расстояние до неё в диаметрах Млечного '
         'Пути, округлённое до целого.',
         'Башка галактикаларга чейин канча Саманчынын жолу батат? Саманчынын жолунун диаметри — '
         '2 · body("Milky Way").radius. names тизмесиндеги ар бир галактика үчүн атын жана ага чейинки аралыкты '
         'Саманчынын жолунун диаметрлери менен бүтүн санга чейин тегеректеп чыгар.'),
        [('Округление до целого: round(x).', 'Бүтүнгө тегеректөө: round(x).')],
        '''
size = 2 * body("Milky Way").radius
for name in names:
    print(name, round(body(name).distance / size))
''',
        ['numbers'],
        scene={'focus': 'Milky Way', 'vars': {'names': ['Large Magellanic Cloud', 'Andromeda Galaxy',
                                                        'Triangulum Galaxy']}},
        variants=[{}, {'vars': {'names': ['Small Magellanic Cloud', 'M32', 'IC 1613', 'NGC 3109']}}]),

    # ------------------------------------------------------------------ 6. The cosmic web
    mission(
        '6-1', ('Закон Хаббла', 'Хаббл мыйзамы'),
        ('Хаббл заметил: чем дальше галактика, тем быстрее она удаляется, v = H0 · d. В списке table — пары '
         '[d, v]: расстояние в мегапарсеках и скорость в км/с. Найди H0 методом наименьших квадратов для прямой '
         'через ноль: H0 = Σ(d·v) / Σ(d²). Выведи H0 с одним знаком.',
         'Хаббл байкаган: галактика канчалык алыс болсо, ошончолук тез алыстайт, v = H0 · d. table тизмесинде '
         '— [d, v] жуптары: мегапарсек менен аралык жана км/с менен ылдамдык. Нөл аркылуу өткөн түз сызык үчүн '
         'эң кичине квадраттар ыкмасы менен H0 ду тап: H0 = Σ(d·v) / Σ(d²). H0 ду бир белги менен чыгар.'),
        [('Пару из списка можно разобрать в цикле: for d, v in table:',
          'Тизмедеги жупту циклде ажыратса болот: for d, v in table:'),
         ('Копи две суммы: top += d * v, bottom += d * d.', 'Эки сумманы топто: top += d * v, bottom += d * d.')],
        '''
top = 0
bottom = 0
for d, v in table:
    top += d * v
    bottom += d * d
print(round(top / bottom, 1))
''',
        ['numbers'],
        scene={'focus': 'Virgo Cluster', 'vars': {'table': hubble_table(70, 5)}},
        variants=[{}, {'vars': {'table': hubble_table(67.4, 8)}}, {'vars': {'table': hubble_table(73, 13)}}],
        require=['for'], tol=0.002),

    mission(
        '6-2', ('Возраст Вселенной', 'Ааламдын жашы'),
        ('Если галактики всегда разлетались с той же скоростью, то возраст Вселенной — 1 / H0. H0 дана в км/с на '
         'мегапарсек (переменная задана): чтобы получить 1/с, раздели её на число км в мегапарсеке — PC · 1e6. '
         'Выведи возраст в миллиардах лет с двумя знаками (секунды / DAY / YEAR / 1e9).',
         'Галактикалар дайыма ошол эле ылдамдык менен тарап кетсе, Ааламдын жашы — 1 / H0. H0 мегапарсекке км/с '
         'менен берилген (өзгөрмө берилген): 1/с алуу үчүн аны мегапарсектеги км санына — PC · 1e6 га бөл. '
         'Жашты миллиард жыл менен эки белги менен чыгар (секунддар / DAY / YEAR / 1e9).'),
        [('Сначала H = H0 / (PC * 1e6), потом t = 1 / H.', 'Адегенде H = H0 / (PC * 1e6), анан t = 1 / H.')],
        '''
H = H0 / (PC * 1e6)
t = 1 / H
print(round(t / DAY / YEAR / 1e9, 2))
''',
        ['numbers'],
        scene={'focus': 'Laniakea', 'vars': {'H0': 70}},
        variants=[{}, {'vars': {'H0': 67.4}}, {'vars': {'H0': 73}}],
        tol=0.002),

    mission(
        '6-3', ('Красное смещение', 'Кызыл жылышуу'),
        ('В списке survey — скопления галактик: [имя, z, l, b], где z — красное смещение, l и b — галактические '
         'долгота и широта в градусах. Расстояние в млн св. лет: d = C · z / H0 · 3.2616 (H0 задана). Для каждого '
         'скопления выведи имя и d целым и поставь точку (d·cos b·cos l, d·cos b·sin l, d·sin b) цветом по z: '
         'z < 0.01 — "blue", z < 0.03 — "green", z < 0.06 — "yellow", иначе "red".',
         'survey тизмесинде — галактикалардын топтору: [аты, z, l, b], мында z — кызыл жылышуу, l жана b — '
         'градус менен галактикалык узундук жана кеңдик. Миллион жарык жылы менен аралык: d = C · z / H0 · '
         '3.2616 (H0 берилген). Ар бир топ үчүн атын жана d ны бүтүн чыгар да, z боюнча түс менен '
         '(d·cos b·cos l, d·cos b·sin l, d·sin b) чекитин кой: z < 0.01 — "blue", z < 0.03 — "green", '
         'z < 0.06 — "yellow", калганы "red".'),
        [('Разбор строки списка: for name, z, l, b in survey:',
          'Тизменин сабын ажыратуу: for name, z, l, b in survey:'),
         ('Градусы в радианы: math.radians(l).', 'Градустан радианга: math.radians(l).')],
        '''
import math
for name, z, l, b in survey:
    d = C * z / H0 * 3.2616
    if z < 0.01:
        color = "blue"
    elif z < 0.03:
        color = "green"
    elif z < 0.06:
        color = "yellow"
    else:
        color = "red"
    lr = math.radians(l)
    br = math.radians(b)
    point(d * math.cos(br) * math.cos(lr), d * math.cos(br) * math.sin(lr), d * math.sin(br), color=color)
    print(name, round(d))
''',
        ['numbers', 'drawing'],
        scene={'focus': 'Laniakea', 'vars': {'survey': SURVEY, 'H0': 70}},
        variants=[{}, {'vars': {'survey': SURVEY[2:], 'H0': 67.4}}],
        start='import math\n', require=['if', 'else'], tol=0.003),

    mission(
        '6-4', ('Скопление', 'Топтолуш'),
        ('В списке galaxies — координаты [x, y, z] галактик в млн св. лет. Раздели пространство на кубики со '
         'стороной cell (задана): кубик галактики — кортеж (int(x // cell), int(y // cell), int(z // cell)). '
         'Посчитай в словаре, сколько галактик в каждом кубике, найди самый населённый, выведи его кортеж и '
         'число галактик в нём и отметь его центр: point((i + 0.5) · cell, (j + 0.5) · cell, (k + 0.5) · cell, '
         'color="red", size=5).',
         'galaxies тизмесинде — галактикалардын миллион жарык жылы менен [x, y, z] координаталары. Мейкиндикти '
         'cell (берилген) жактуу кубиктерге бөл: галактиканын кубиги — (int(x // cell), int(y // cell), '
         'int(z // cell)) кортежи. Сөздүктө ар бир кубикте канча галактика барын эсепте, эң көп болгонун тап, '
         'анын кортежин жана андагы галактикалардын санын чыгар да, борборун белгиле: point((i + 0.5) · cell, '
         '(j + 0.5) · cell, (k + 0.5) · cell, color="red", size=5).'),
        [('Ключ словаря может быть кортежем: counts[key] = counts.get(key, 0) + 1.',
          'Сөздүктүн ачкычы кортеж боло алат: counts[key] = counts.get(key, 0) + 1.'),
         ('Ключ с наибольшим значением: max(counts, key=lambda k: counts[k]).',
          'Эң чоң маанидеги ачкыч: max(counts, key=lambda k: counts[k]).')],
        '''
counts = {}
for x, y, z in galaxies:
    key = (int(x // cell), int(y // cell), int(z // cell))
    counts[key] = counts.get(key, 0) + 1
best = max(counts, key=lambda k: counts[k])
print(best, counts[best])
i, j, k = best
point((i + 0.5) * cell, (j + 0.5) * cell, (k + 0.5) * cell, color="red", size=5)
''',
        ['numbers', 'drawing'],
        scene={'focus': 'Laniakea', 'vars': {'galaxies': web_points(3, [((30, -50, 10), 30), ((-60, 40, -20), 22)]),
                                             'cell': 20}},
        variants=[{}, {'vars': {'galaxies': web_points(17, [((-70, -30, 50), 28), ((50, 50, -70), 20)]),
                                'cell': 20}}],
        require=['dict', 'tuple'], steps=30000),

    mission(
        '6-5', ('Пустота', 'Боштук'),
        ('Между нитями космической паутины — огромные пустоты. В списке galaxies — точки [x, y] в квадрате '
         '200 × 200 млн св. лет. Раздели его на сетку 10 × 10 клеток по 20 млн св. лет и посчитай галактики в '
         'клетках: grid[int(x // 20)][int(y // 20)]. Найди самый большой пустой квадрат из k × k клеток: перебирай '
         'k от 10 вниз, внутри i от 0 и j от 0 (левый нижний угол), первый найденный и есть ответ. Выведи его '
         'сторону и угол в млн св. лет (k·20, i·20, j·20) и обведи его: path с точками углов по кругу, первый угол '
         'ещё раз в конце, color="red".',
         'Космостук желенин жиптеринин ортосунда — чоң боштуктар. galaxies тизмесинде — 200 × 200 млн жарык '
         'жылы квадраттагы [x, y] чекиттери. Аны 20 млн жарык жылынан 10 × 10 клеткалуу торго бөл да, '
         'клеткалардагы галактикаларды сана: grid[int(x // 20)][int(y // 20)]. k × k клеткадан турган эң чоң '
         'бош квадратты тап: k ны 10дон ылдый, ичинде i ни 0дон жана j ни 0дон (сол ылдыйкы бурч) текшер, '
         'биринчи табылганы — жооп. Анын жагын жана бурчун млн жарык жылы менен (k·20, i·20, j·20) чыгар да, '
         'аны курчап тарт: бурчтардын чекиттери менен айлана path, биринчи бурч аягында дагы бир жолу, '
         'color="red".'),
        [('Сетка нулей: grid = [[0] * 10 for i in range(10)].',
          'Нөлдөрдүн тору: grid = [[0] * 10 for i in range(10)].'),
         ('Квадрат при k, i, j пуст, если во всех клетках grid[i + a][j + b] ноль, a и b от 0 до k − 1.',
          'k, i, j болгондо квадрат бош, эгер бардык grid[i + a][j + b] клеткаларында нөл болсо, a жана b 0дон '
          'k − 1ге чейин.'),
         ('Функция empty(k, i, j) с return упростит выход из вложенных циклов.',
          'return бар empty(k, i, j) функциясы уюшкан циклдерден чыгууну жеңилдетет.')],
        '''
grid = [[0] * 10 for i in range(10)]
for x, y in galaxies:
    grid[int(x // 20)][int(y // 20)] += 1


def empty(k, i, j):
    for a in range(k):
        for b in range(k):
            if grid[i + a][j + b] > 0:
                return False
    return True


def biggest():
    for k in range(10, 0, -1):
        for i in range(11 - k):
            for j in range(11 - k):
                if empty(k, i, j):
                    return k, i, j


k, i, j = biggest()
x, y, s = i * 20, j * 20, k * 20
print(s, x, y)
path([(x, y), (x + s, y), (x + s, y + s), (x, y + s), (x, y)], color="red")
''',
        ['numbers', 'drawing'],
        scene={'focus': 'Bootes Void', 'vars': {'galaxies': void_points(4, (5, 2), 4)}},
        variants=[{}, {'vars': {'galaxies': void_points(9, (1, 6), 3)}}],
        require=['for', 'def'], steps=80000),

    mission(
        '6-6', ('Свет из прошлого', 'Өткөндөн келген жарык'),
        ('Мы видим объекты такими, какими они были, когда от них ушёл свет. Напиши функцию light_years(name): '
         'для тел Солнечной системы (b.kind в списке ["sun", "planet", "dwarf", "moon", "asteroid", "comet"]) '
         'distance в км, и время — b.distance / C / DAY / YEAR лет; для остальных distance уже в св. годах, и '
         'это и есть годы. Для каждого имени из names выведи имя и годы f-строкой с форматом :.3g.',
         'Биз объекттерди алардан жарык чыккандагыдай көрөбүз. light_years(name) функциясын жаз: Күн '
         'системасынын телолору үчүн (b.kind ["sun", "planet", "dwarf", "moon", "asteroid", "comet"] '
         'тизмесинде) distance км менен, убакыт — b.distance / C / DAY / YEAR жыл; калгандары үчүн distance '
         'жарык жылы менен, бул эле жылдар. names тизмесиндеги ар бир ат үчүн атын жана жылдарды f-сап менен '
         ':.3g форматында чыгар.'),
        [('Проверка «в списке»: if b.kind in [...]:', '«Тизмеде» текшерүү: if b.kind in [...]:'),
         ('Формат: f"{name} {light_years(name):.3g}".', 'Формат: f"{name} {light_years(name):.3g}".')],
        '''
def light_years(name):
    b = body(name)
    if b.kind in ["sun", "planet", "dwarf", "moon", "asteroid", "comet"]:
        return b.distance / C / DAY / YEAR
    return b.distance


for name in names:
    print(f"{name} {light_years(name):.3g}")
''',
        ['numbers'],
        scene={'date': '2027-01-01 00:00', 'focus': 'Laniakea',
               'vars': {'names': ['Moon', 'Sun', 'Mars', 'Neptune', 'Proxima Centauri', 'Pleiades', 'Omega Centauri',
                                  'Andromeda Galaxy', 'Virgo Cluster']}},
        variants=[{}, {'date': '2027-09-01 00:00',
                       'vars': {'names': ['Moon', 'Jupiter', 'Sirius', 'Orion Nebula', 'Large Magellanic Cloud',
                                          'Coma Cluster']}}],
        require=['def', 'return'], tol=0.01),
]
