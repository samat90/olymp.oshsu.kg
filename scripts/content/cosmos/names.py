"""Russian and Kyrgyz names of constellations and stars."""
import re
import unicodedata

# abbr: (Russian, Russian genitive, Kyrgyz or None when the Russian form is used)
CONSTELLATIONS = {
    'And': ('Андромеда', 'Андромеды', None),
    'Ant': ('Насос', 'Насоса', None),
    'Aps': ('Райская Птица', 'Райской Птицы', None),
    'Aqr': ('Водолей', 'Водолея', 'Суу куюучу'),
    'Aql': ('Орёл', 'Орла', 'Бүркүт'),
    'Ara': ('Жертвенник', 'Жертвенника', None),
    'Ari': ('Овен', 'Овна', 'Кой'),
    'Aur': ('Возничий', 'Возничего', None),
    'Boo': ('Волопас', 'Волопаса', None),
    'Cae': ('Резец', 'Резца', None),
    'Cam': ('Жираф', 'Жирафа', None),
    'Cnc': ('Рак', 'Рака', None),
    'CVn': ('Гончие Псы', 'Гончих Псов', None),
    'CMa': ('Большой Пёс', 'Большого Пса', 'Чоң Ит'),
    'CMi': ('Малый Пёс', 'Малого Пса', 'Кичи Ит'),
    'Cap': ('Козерог', 'Козерога', 'Тоо теке'),
    'Car': ('Киль', 'Киля', None),
    'Cas': ('Кассиопея', 'Кассиопеи', None),
    'Cen': ('Центавр', 'Центавра', None),
    'Cep': ('Цефей', 'Цефея', None),
    'Cet': ('Кит', 'Кита', None),
    'Cha': ('Хамелеон', 'Хамелеона', None),
    'Cir': ('Циркуль', 'Циркуля', None),
    'Col': ('Голубь', 'Голубя', 'Көгүчкөн'),
    'Com': ('Волосы Вероники', 'Волос Вероники', None),
    'CrA': ('Южная Корона', 'Южной Короны', None),
    'CrB': ('Северная Корона', 'Северной Короны', None),
    'Crv': ('Ворон', 'Ворона', 'Карга'),
    'Crt': ('Чаша', 'Чаши', None),
    'Cru': ('Южный Крест', 'Южного Креста', None),
    'Cyg': ('Лебедь', 'Лебедя', 'Ак куу'),
    'Del': ('Дельфин', 'Дельфина', None),
    'Dor': ('Золотая Рыба', 'Золотой Рыбы', None),
    'Dra': ('Дракон', 'Дракона', 'Ажыдаар'),
    'Equ': ('Малый Конь', 'Малого Коня', None),
    'Eri': ('Эридан', 'Эридана', None),
    'For': ('Печь', 'Печи', None),
    'Gem': ('Близнецы', 'Близнецов', 'Эгиздер'),
    'Gru': ('Журавль', 'Журавля', 'Турна'),
    'Her': ('Геркулес', 'Геркулеса', None),
    'Hor': ('Часы', 'Часов', None),
    'Hya': ('Гидра', 'Гидры', None),
    'Hyi': ('Южная Гидра', 'Южной Гидры', None),
    'Ind': ('Индеец', 'Индейца', None),
    'Lac': ('Ящерица', 'Ящерицы', 'Кескелдирик'),
    'Leo': ('Лев', 'Льва', 'Арстан'),
    'LMi': ('Малый Лев', 'Малого Льва', 'Кичи Арстан'),
    'Lep': ('Заяц', 'Зайца', 'Коён'),
    'Lib': ('Весы', 'Весов', 'Таразы'),
    'Lup': ('Волк', 'Волка', 'Карышкыр'),
    'Lyn': ('Рысь', 'Рыси', 'Сүлөөсүн'),
    'Lyr': ('Лира', 'Лиры', None),
    'Men': ('Столовая Гора', 'Столовой Горы', None),
    'Mic': ('Микроскоп', 'Микроскопа', None),
    'Mon': ('Единорог', 'Единорога', 'Жалгыз мүйүз'),
    'Mus': ('Муха', 'Мухи', 'Чымын'),
    'Nor': ('Наугольник', 'Наугольника', None),
    'Oct': ('Октант', 'Октанта', None),
    'Oph': ('Змееносец', 'Змееносца', None),
    'Ori': ('Орион', 'Ориона', None),
    'Pav': ('Павлин', 'Павлина', 'Тоос'),
    'Peg': ('Пегас', 'Пегаса', None),
    'Per': ('Персей', 'Персея', None),
    'Phe': ('Феникс', 'Феникса', None),
    'Pic': ('Живописец', 'Живописца', None),
    'Psc': ('Рыбы', 'Рыб', 'Балыктар'),
    'PsA': ('Южная Рыба', 'Южной Рыбы', 'Түштүк Балык'),
    'Pup': ('Корма', 'Кормы', None),
    'Pyx': ('Компас', 'Компаса', None),
    'Ret': ('Сетка', 'Сетки', None),
    'Sge': ('Стрела', 'Стрелы', 'Жебе'),
    'Sgr': ('Стрелец', 'Стрельца', 'Жаачы'),
    'Sco': ('Скорпион', 'Скорпиона', 'Чаян'),
    'Scl': ('Скульптор', 'Скульптора', None),
    'Sct': ('Щит', 'Щита', 'Калкан'),
    'Ser': ('Змея', 'Змеи', 'Жылан'),
    'Sex': ('Секстант', 'Секстанта', None),
    'Tau': ('Телец', 'Тельца', 'Торпок'),
    'Tel': ('Телескоп', 'Телескопа', None),
    'Tri': ('Треугольник', 'Треугольника', 'Үч бурчтук'),
    'TrA': ('Южный Треугольник', 'Южного Треугольника', 'Түштүк Үч бурчтук'),
    'Tuc': ('Тукан', 'Тукана', None),
    'UMa': ('Большая Медведица', 'Большой Медведицы', 'Чоң Аюу'),
    'UMi': ('Малая Медведица', 'Малой Медведицы', 'Кичи Аюу'),
    'Vel': ('Паруса', 'Парусов', None),
    'Vir': ('Дева', 'Девы', 'Бийкеч'),
    'Vol': ('Летучая Рыба', 'Летучей Рыбы', None),
    'Vul': ('Лисичка', 'Лисички', 'Түлкү'),
}

GREEK = [
    ('Alp', 'α', 'Alpha', 'Альфа'), ('Bet', 'β', 'Beta', 'Бета'), ('Gam', 'γ', 'Gamma', 'Гамма'),
    ('Del', 'δ', 'Delta', 'Дельта'), ('Eps', 'ε', 'Epsilon', 'Эпсилон'), ('Zet', 'ζ', 'Zeta', 'Дзета'),
    ('Eta', 'η', 'Eta', 'Эта'), ('The', 'θ', 'Theta', 'Тета'), ('Iot', 'ι', 'Iota', 'Йота'),
    ('Kap', 'κ', 'Kappa', 'Каппа'), ('Lam', 'λ', 'Lambda', 'Лямбда'), ('Mu', 'μ', 'Mu', 'Мю'),
    ('Nu', 'ν', 'Nu', 'Ню'), ('Xi', 'ξ', 'Xi', 'Кси'), ('Omi', 'ο', 'Omicron', 'Омикрон'),
    ('Pi', 'π', 'Pi', 'Пи'), ('Rho', 'ρ', 'Rho', 'Ро'), ('Sig', 'σ', 'Sigma', 'Сигма'),
    ('Tau', 'τ', 'Tau', 'Тау'), ('Ups', 'υ', 'Upsilon', 'Ипсилон'), ('Phi', 'φ', 'Phi', 'Фи'),
    ('Chi', 'χ', 'Chi', 'Хи'), ('Psi', 'ψ', 'Psi', 'Пси'), ('Ome', 'ω', 'Omega', 'Омега'),
]
GREEK_BY_CODE = {code: (sym, en, ru) for code, sym, en, ru in GREEK}
SUPER = {'1': '¹', '2': '²', '3': '³', '4': '⁴', '5': '⁵', '6': '⁶', '7': '⁷', '8': '⁸', '9': '⁹'}

# Proper names by HIP (or by Gliese name when there is no HIP): (en, ru, ky or None).
STAR_OVERRIDES = {
    '70890': ('Proxima Centauri', 'Проксима Центавра', None),
    '71683': ('Alpha Centauri A', 'Альфа Центавра A', None),
    '71681': ('Alpha Centauri B', 'Альфа Центавра B', None),
    '87937': ("Barnard's Star", 'Звезда Барнарда', None),
    'Gl 406': ('Wolf 359', 'Вольф 359', None),
    '54035': ('Lalande 21185', 'Лаланд 21185', None),
    'Gl 65A': ('Luyten 726-8 A', 'Лейтен 726-8 A', None),
    'Gl 65B': ('Luyten 726-8 B', 'Лейтен 726-8 B', None),
    '32349': ('Sirius', 'Сириус', None),
    'Gl 244B': ('Sirius B', 'Сириус B', None),
    '92403': ('Ross 154', 'Росс 154', None),
    'Gl 905': ('Ross 248', 'Росс 248', None),
    '16537': ('Epsilon Eridani', 'Эпсилон Эридана', None),
    '114046': ('Lacaille 9352', 'Лакайль 9352', None),
    '57548': ('Ross 128', 'Росс 128', None),
    'Gl 866A': ('EZ Aquarii', 'EZ Водолея', None),
    '91772': ('Struve 2398 B', 'Струве 2398 B', None),
    '91768': ('Struve 2398 A', 'Струве 2398 A', None),
    '104214': ('61 Cygni A', '61 Лебедя A', None),
    '104217': ('61 Cygni B', '61 Лебедя B', None),
    '37279': ('Procyon', 'Процион', None),
    'Gl 280B': ('Procyon B', 'Процион B', None),
    '1475': ('Groombridge 34 A', 'Грумбридж 34 A', None),
    'Gl 15B': ('Groombridge 34 B', 'Грумбридж 34 B', None),
    '108870': ('Epsilon Indi', 'Эпсилон Индейца', None),
    'GJ 1111': ('DX Cancri', 'DX Рака', None),
    '8102': ('Tau Ceti', 'Тау Кита', None),
    '5643': ('YZ Ceti', 'YZ Кита', None),
    '36208': ("Luyten's Star", 'Звезда Лейтена', None),
    '24186': ("Kapteyn's Star", 'Звезда Каптейна', None),
    '105090': ('Lacaille 8760', 'Лакайль 8760', None),
    '110893': ('Kruger 60 A', 'Крюгер 60 A', None),
    'Gl 860B': ('Kruger 60 B', 'Крюгер 60 B', None),
    '30920': ('Ross 614', 'Росс 614', None),
    '3829': ("Van Maanen's Star", 'Звезда ван Маанена', None),
    '80824': ('Wolf 1061', 'Вольф 1061', None),
    'GJ 1061': ('Gliese 1061', 'Глизе 1061', None),
    '439': ('Gliese 1', 'Глизе 1', None),
    '113020': ('Gliese 876', 'Глизе 876', None),
    '19849': ('40 Eridani A', '40 Эридана A', None),
    'Gl 166B': ('40 Eridani B', '40 Эридана B', None),
    'Gl 166C': ('40 Eridani C', '40 Эридана C', None),
    '88601': ('70 Ophiuchi A', '70 Змееносца A', None),
    'Gl 702B': ('70 Ophiuchi B', '70 Змееносца B', None),
    '97649': ('Altair', 'Альтаир', None),
    '96100': ('Sigma Draconis', 'Сигма Дракона', None),
    '84405': ('36 Ophiuchi A', '36 Змееносца A', None),
    'Gl 663B': ('36 Ophiuchi B', '36 Змееносца B', None),
    '3821': ('Eta Cassiopeiae A', 'Эта Кассиопеи A', None),
    'Gl 34B': ('Eta Cassiopeiae B', 'Эта Кассиопеи B', None),
    '15510': ('82 Eridani', '82 Эридана', None),
    'Gl 194B': ('Capella B', 'Капелла B', None),
    '99240': ('Delta Pavonis', 'Дельта Павлина', None),
}

# Russian forms of IAU proper names (HYG 'proper'); a tuple adds a Kyrgyz form.
RU_PROPER = {
    'Sol': 'Солнце',
    'Chertan': 'Хертан',
    'p Eridani': 'p Эридана',
    'Vega': 'Вега',
    'Betelgeuse': 'Бетельгейзе',
    'Polaris': ('Полярная', 'Темир казык'),
    'Rigel': 'Ригель',
    'Arcturus': 'Арктур',
    'Capella': 'Капелла',
    'Aldebaran': 'Альдебаран',
    'Antares': 'Антарес',
    'Spica': 'Спика',
    'Pollux': 'Поллукс',
    'Castor': 'Кастор',
    'Fomalhaut': 'Фомальгаут',
    'Deneb': 'Денеб',
    'Regulus': 'Регул',
    'Canopus': 'Канопус',
    'Achernar': 'Ахернар',
    'Acrux': 'Акрукс',
    'Mimosa': 'Мимоза',
    'Hadar': 'Хадар',
    'Bellatrix': 'Беллатрикс',
    'Alnilam': 'Альнилам',
    'Alnitak': 'Альнитак',
    'Mintaka': 'Минтака',
    'Saiph': 'Саиф',
    'Dubhe': 'Дубхе',
    'Merak': 'Мерак',
    'Phecda': 'Фекда',
    'Megrez': 'Мегрец',
    'Alioth': 'Алиот',
    'Mizar': 'Мицар',
    'Alkaid': 'Бенетнаш',
    'Alcor': 'Алькор',
    'Algol': 'Алголь',
    'Mirfak': 'Мирфак',
    'Alpheratz': 'Альферац',
    'Schedar': 'Шедар',
    'Caph': 'Каф',
    'Hamal': 'Хамаль',
    'Alcyone': 'Альциона',
    'Kochab': 'Кохаб',
    'Pherkad': 'Феркад',
    'Rasalhague': 'Расальхаге',
    'Kaus Australis': 'Каус Австралис',
    'Nunki': 'Нунки',
    'Shaula': 'Шаула',
    'Peacock': 'Павлин',
    'Alnair': 'Альнаир',
    'Miaplacidus': 'Миаплацидус',
    'Avior': 'Авиор',
    'Suhail': 'Сухаиль',
    'Adhara': 'Адара',
    'Wezen': 'Везен',
    'Alhena': 'Альхена',
    'Menkalinan': 'Менкалинан',
    'Denebola': 'Денебола',
    'Algieba': 'Альгиеба',
    'Alphard': 'Альфард',
    'Alphecca': 'Гемма',
    'Thuban': 'Тубан',
    'Eltanin': 'Этамин',
    'Sadr': 'Садр',
    'Albireo': 'Альбирео',
    'Markab': 'Маркаб',
    'Scheat': 'Шеат',
    'Algenib': 'Альгениб',
    'Enif': 'Эниф',
    'Alderamin': 'Альдерамин',
    'Sheratan': 'Шератан',
    'Menkar': 'Менкар',
    'Diphda': 'Дифда',
    'Mira': 'Мира',
    'Alpha Lupi': 'Альфа Волка',
    'Atria': 'Атрия',
    'Gacrux': 'Гакрукс',
    'Menkent': 'Менкент',
    'Theta Carinae': 'Тета Киля',
}

_TRANS = [
    ('shch', 'щ'), ('sch', 'ш'), ('kh', 'х'), ('zh', 'ж'), ('ch', 'ч'), ('sh', 'ш'), ('ph', 'ф'), ('th', 'т'),
    ('ya', 'я'), ('yu', 'ю'), ('ye', 'е'), ('ts', 'ц'), ('ck', 'к'), ('qu', 'кв'), ('ou', 'у'), ('ee', 'и'),
    ('oo', 'у'), ('ai', 'аи'), ('ei', 'ей'), ('ay', 'ай'), ('ey', 'ей'), ('oy', 'ой'), ('uy', 'уй'),
    ('a', 'а'), ('b', 'б'), ('c', 'к'), ('d', 'д'), ('e', 'е'), ('f', 'ф'), ('g', 'г'), ('h', 'х'), ('i', 'и'),
    ('j', 'дж'), ('k', 'к'), ('l', 'л'), ('m', 'м'), ('n', 'н'), ('o', 'о'), ('p', 'п'), ('q', 'к'), ('r', 'р'),
    ('s', 'с'), ('t', 'т'), ('u', 'у'), ('v', 'в'), ('w', 'в'), ('x', 'кс'), ('y', 'и'), ('z', 'з'),
]


def translit(text):
    """Plain Latin to Cyrillic transliteration for names with no settled Russian form."""
    text = ''.join(ch for ch in unicodedata.normalize('NFKD', text) if not unicodedata.combining(ch))
    out = []
    for word in re.split(r'(\W+)', text):
        if len(word) == 1 and word.isupper() or word.isdigit():
            out.append(word)
            continue
        low = word.lower()
        res = ''
        i = 0
        while i < len(low):
            for src, dst in _TRANS:
                if low.startswith(src, i):
                    res += dst
                    i += len(src)
                    break
            else:
                res += word[i]
                i += 1
        if res.startswith('е') and low.startswith('e'):
            res = 'э' + res[1:]
        if word[:1].isupper():
            res = res[:1].upper() + res[1:]
        out.append(res)
    return ''.join(out)


def greek(code):
    """('α¹', 'Alpha¹', 'Альфа¹') for a HYG Bayer code like 'Alp-1', else None."""
    if not code:
        return None
    base, _, num = code.partition('-')
    if base not in GREEK_BY_CODE:
        return None
    sym, en, ru = GREEK_BY_CODE[base]
    sup = ''.join(SUPER.get(ch, ch) for ch in num)
    return sym + sup, en + sup, ru + sup


def gliese_number(gl):
    match = re.match(r'(Gl|GJ|NN|Wo)\s*(.+)$', gl or '')
    if not match:
        return None
    num = match.group(2).strip()
    num = re.sub(r'^(\d+(?:\.\d+)?)([A-Z])$', r'\1 \2', num)
    return num


def ky_of(ru, ky=None):
    return ky or ru
