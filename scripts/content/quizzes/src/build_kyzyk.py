"""Кыргызча викторина «Кызыктуу дүйнө жана табышмактар»: python3 src/build_kyzyk.py <папка викторин>.

Пишет <папка>/kyzyk-dunyo/quiz.json и картинки (нарисованы здесь же, SVG → PNG, нужен cairosvg).
"""
import hashlib
import json
import math
import os
import random
import sys

import cairosvg

sys.path.insert(0, os.path.dirname(__file__))
from pics import circle, line, path, rect, svg, text  # noqa: E402

KEY = 'kyzyk-dunyo'
YES, NO = 'Чын', 'Жалган'
TF = 'Чынбы же жалганбы? '

# (type, text, options or answer, explanation, picture, weight); for single the first option is the right one.
QUESTIONS = [
    ('single', 'Баштоо үчүн, упайсыз: осьминогдун канча жүрөгү бар?', ['Үч', 'Бир', 'Эки', 'Сегиз'],
     'Үч жүрөгү бар: экөө бакалоорлоруна, бирөө бүт денесине кан айдайт. Каны көгүш түстө болот.', 'octopus', 0),
    ('tf', TF + 'Ай Жерден жыл сайын болжол менен 4 см алыстап баратат.', True,
     'Чын. Ай жылына орто эсеп менен 3,8 см алыстайт. Муну Айда калтырылган күзгүлөргө лазер жиберип өлчөшөт.',
     None, 1),
    ('single', 'Жөө жарышта сен экинчи орундагы күлүктү озуп өттүң. Азыр кайсы орундасың?',
     ['Экинчи', 'Биринчи', 'Үчүнчү', 'Акыркы'],
     'Экинчи. Экинчини озуп өтсөң, анын ордун ээлейсиң, биринчи дагы эле алдыда.', None, 1),
    ('single', 'Күндүн жарыгы Жерге болжол менен канча убакытта жетет?',
     ['8 мүнөттө', '8 секундда', '8 саатта', '8 күндө'],
     'Болжол менен 8 мүнөт 20 секундда. Демек, биз Күндү 8 мүнөт мурунку абалында көрөбүз.', None, 1),
    ('text', 'Көлдөгү лотостун жалбырактары күн сайын эки эсе көбөйөт жана 48 күндө бүт көлдү каптайт. '
     'Көлдүн жарымын канча күндө каптайт? Санды жазыңыз.', ['47'],
     '47 күндө: акыркы күнү жалбырактар дагы эки эсе көбөйүп, жарым көл толук көлгө айланат.', 'pond', 1),
    ('tf', TF + 'Жирафтын моюнунда адамдыкындай эле 7 омуртка бар.', True,
     'Чын. Дээрлик бардык сүт эмүүчүлөрдүн моюнунда 7 омуртка бар, жирафтыкы жөн гана абдан узун.', None, 1),
    ('single', 'Бөлмөнүн төрт бурчунун ар биринде бирден мышык отурат. Ар бир мышыктын алдында 3 мышык отурат. '
     'Бөлмөдө баары канча мышык бар?', ['4', '8', '12', '16'],
     'Төртөө гана: ар бир мышык калган үчөөнү көрүп отурат.', 'cats', 1),
    ('single', 'Кайсы жаныбар мээсинин жарымы менен уктап, бир көзүн ачык калтыра алат?',
     ['Дельфин', 'Пил', 'Мышык', 'Жылкы'],
     'Дельфин дем алуу үчүн суунун бетине чыгып турушу керек, ошондуктан уктаганда мээсинин жарымы ойгоо калат.',
     None, 1),
    ('text', 'Катарды улантыңыз: 1, 1, 2, 3, 5, 8, …', ['13'],
     '13. Ар бир сан мурунку экөөнүн суммасы: 5 + 8 = 13. Бул Фибоначчинин катары.', None, 1),
    ('tf', TF + 'Улуу Кытай сепили космостон жөнөкөй көз менен көрүнөт.', False,
     'Жалган. Сепил узун болгону менен тар, түсү да айланасындагы жерге окшош. Орбитадан аны жөнөкөй көз менен '
     'көрүү дээрлик мүмкүн эмес, муну космонавттар да айтышкан.', None, 1),
    ('single', 'Тыныгуу, упайсыз. Табышмак: тиши бар, бирок тиштебейт. Бул эмне?',
     ['Тарак', 'Ит', 'Китеп', 'Кашык'], '', None, 0),
    ('single', 'Адамдын денесиндеги эң кичинекей сөөк кайда жайгашкан?',
     ['Кулакта', 'Мурунда', 'Колдун манжасында', 'Буттун манжасында'],
     'Кулакта: үзөңгү сөөкчөсүнүн узундугу болгону 3 мм чамасында.', None, 1),
    ('single', 'Бир киши сүрөттү көрсөтүп: «Менин бир туугандарым жок, бирок бул кишинин атасы — менин атамдын уулу» '
     'дейт. Сүрөттө ким?', ['Анын уулу', 'Өзү', 'Анын атасы', 'Анын небереси'],
     'Бир тууганы жок болгондуктан, «атамдын уулу» — ал өзү. Демек, сүрөттөгү кишинин атасы ушул киши, '
     'сүрөттө анын уулу.', 'photo', 1),
    ('tf', TF + 'Пингвиндер Түндүк уюлда да жашашат.', False,
     'Жалган. Пингвиндер негизинен Түштүк жарым шарда жашайт, Түндүк уюлда алар жок. Ал жакта ак аюулар бар.',
     None, 1),
    ('word', 'Табышмак: күндүз уктайт, түндө учат, караңгыда үн менен «көрөт». Тамгалардан сөз кураңыз.',
     'ЖАРГАНАТ',
     'Жарганат караңгыда үн чыгарып, кайтып келген жаңырыкты угуп жол табат.', None, 1),
    ('order', 'Планеталарды кичинесинен чоңуна карай тизиңиз.', ['Меркурий', 'Марс', 'Жер', 'Юпитер'],
     'Меркурий эң кичинекей, Юпитер эң чоң: анын ичине миңден ашык Жер батмак.', None, 1),
    ('single', 'Канчалык көп таштасаң, артыңда ошончолук көп из калат. Бул эмне?',
     ['Кадам', 'Сөз', 'Убакыт', 'Акча'], 'Кадам: канча көп кадам ташталса, артта ошончо из калат.', None, 1),
    ('single', 'Чоң кишинин денесинде канча сөөк бар?', ['206', '106', '306', '406'],
     '206. Ымыркай 300гө жакын сөөк менен төрөлөт, кийин алардын айрымдары биригип кетет.', None, 1),
    ('text', 'Катарды улантыңыз: 2, 6, 12, 20, 30, …', ['42'],
     '42. Айырмалары 4, 6, 8, 10, кийинкиси 12: 30 + 12 = 42.', None, 1),
    ('single', 'Кайсы куш артка карай уча алат?', ['Колибри', 'Бүркүт', 'Таранчы', 'Үкү'],
     'Колибри канаттарын секундасына ондогон жолу кагып, абада бир жерде туруп да, артка да уча алат.', None, 1),
    ('tf', TF + 'Венера Күнгө эң жакын турган Меркурийден да ысык.', True,
     'Чын. Венеранын калың атмосферасы жылуулукту кармап турат, анын бетинде 460 °C чамасында.', None, 1),
    ('single', 'Финал, эки эсе упай! Айгеримдин апасынын төрт баласы бар. Үчөөнүн аты: Дүйшөн, Шейшен, Шаршен. '
     'Төртүнчүсүнүн аты эмне?', ['Айгерим', 'Бейшен', 'Жумагүл', 'Ишен'],
     'Айгерим: ал суроонун башында эле айтылган, ал да ошол апанын баласы.', None, 2),
]
TIMES = {'single': 20, 'tf': 15, 'text': 30, 'word': 30, 'order': 30}

TITLE = 'Кызыктуу дүйнө жана табышмактар'
DESCRIPTION = ('%d суроо: дүйнө тууралуу таң калыштуу фактылар, «чынбы же жалганбы» жана логикалык табышмактар. '
               'Ар бир жооптон кийин кыска түшүндүрмө.' % len(QUESTIONS))

W = '#ffffff'
NIGHT1, NIGHT2 = '#1e1b4b', '#7c3aed'


def cover():
    body = ('<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="%s"/>'
            '<stop offset="1" stop-color="%s"/></linearGradient></defs>' % (NIGHT1, NIGHT2))
    body += '<rect width="800" height="450" fill="url(#g)"/>'
    rnd = random.Random(KEY)
    for _ in range(40):
        x, y = rnd.uniform(10, 790), rnd.uniform(10, 440)
        if 40 < x < 500 and 140 < y < 320:
            continue
        body += circle(x, y, rnd.uniform(1, 2.6), fill='#ffffffaa', stroke='none', sw=0)
    body += text(60, 200, 'Кызыктуу дүйнө', 50, W, 'start', 'bold')
    body += text(62, 250, 'жана табышмактар', 34, W, 'start')
    body += text(62, 300, '%d суроо' % len(QUESTIONS), 26, '#ffffffcc', 'start')
    # A planet with a ring and a big question mark.
    ring = 'transform="rotate(-18 650 225)"'
    body += '<ellipse cx="650" cy="225" rx="130" ry="30" fill="none" stroke="#fde68a" stroke-width="8" %s/>' % ring
    body += circle(650, 225, 82, fill='#f59e0b', stroke='#fde68a', sw=6)
    body += path('M 585 205 Q 650 188 715 208', stroke='#fbbf24', sw=9)
    body += path('M 582 250 Q 650 266 718 246', stroke='#d97706', sw=9)
    body += '<path d="M 520 225 A 130 30 0 0 0 780 225" fill="none" stroke="#fde68a" stroke-width="8" %s/>' % ring
    body += text(650, 258, '?', 100, W, weight='bold')
    return svg(body, NIGHT1)


def octopus():
    body = ''
    for i in range(8):
        x0 = 300 + i * 28
        sway = 22 if i % 2 else -22
        body += path('M %d 250 C %d 310 %d 340 %d 400' % (x0, x0 + sway, x0 - sway, x0 + sway * 0.6),
                     stroke='#db2777', sw=22, extra='stroke-linecap="round"')
    body += '<ellipse cx="400" cy="185" rx="130" ry="115" fill="#ec4899" stroke="#be185d" stroke-width="6"/>'
    for x in (350, 450):
        body += circle(x, 190, 26, fill=W, stroke='#831843', sw=4) + circle(x + 4, 194, 11, fill='#1f2937', stroke='none')
    body += path('M 375 240 Q 400 262 425 240', stroke='#831843', sw=5, extra='stroke-linecap="round"')
    for (x, y, r) in ((620, 120, 14), (650, 80, 9), (600, 70, 7), (160, 140, 12), (190, 95, 8)):
        body += circle(x, y, r, fill='none', stroke='#7dd3fc', sw=4)
    return svg(body, '#e0f2fe')


def pond():
    body = '<ellipse cx="400" cy="235" rx="360" ry="190" fill="#38bdf8" stroke="#0369a1" stroke-width="6"/>'
    rnd = random.Random(KEY + 'pond')
    pads = []
    while len(pads) < 20:
        x, y = rnd.uniform(70, 390), rnd.uniform(70, 400)
        if ((x - 400) / 330) ** 2 + ((y - 235) / 160) ** 2 > 1:
            continue
        if any(math.hypot(x - a, y - b) < 60 for a, b in pads):
            continue
        pads.append((x, y))
    for x, y in pads:
        a = math.radians(rnd.uniform(0, 360))
        body += circle(x, y, 27, fill='#22c55e', stroke='#15803d', sw=3)
        body += path('M %g %g L %g %g L %g %g Z' % (x, y, x + 32 * math.cos(a), y + 32 * math.sin(a),
                                                    x + 32 * math.cos(a + .5), y + 32 * math.sin(a + .5)),
                     fill='#38bdf8', stroke='none', sw=0)
    fx, fy = pads[3]
    for k in range(6):
        a = math.radians(k * 60)
        body += '<ellipse cx="%g" cy="%g" rx="7" ry="14" fill="#f9a8d4" transform="rotate(%d %g %g)"/>' % (
            fx + 10 * math.sin(a), fy - 10 * math.cos(a), k * 60, fx + 10 * math.sin(a), fy - 10 * math.cos(a))
    body += circle(fx, fy, 6, fill='#facc15', stroke='none', sw=0)
    body += line(400, 60, 400, 410, '#ffffff', 4, dash='14 10')
    return svg(body, '#dcfce7')


def cat(cx, cy, angle):
    g = '<g transform="rotate(%g %g %g)">' % (angle, cx, cy)
    g += path('M %g %g L %g %g L %g %g Z' % (cx - 40, cy - 18, cx - 30, cy - 62, cx - 8, cy - 38), fill='#fb923c',
              stroke='#9a3412', sw=4)
    g += path('M %g %g L %g %g L %g %g Z' % (cx + 40, cy - 18, cx + 30, cy - 62, cx + 8, cy - 38), fill='#fb923c',
              stroke='#9a3412', sw=4)
    g += circle(cx, cy, 44, fill='#fb923c', stroke='#9a3412', sw=4)
    g += circle(cx - 16, cy - 6, 7, fill='#1f2937', stroke='none', sw=0)
    g += circle(cx + 16, cy - 6, 7, fill='#1f2937', stroke='none', sw=0)
    g += path('M %g %g L %g %g L %g %g Z' % (cx - 6, cy + 10, cx + 6, cy + 10, cx, cy + 17), fill='#be185d',
              stroke='none', sw=0)
    for s in (-1, 1):
        g += line(cx + s * 12, cy + 16, cx + s * 46, cy + 10, '#9a3412', 2)
        g += line(cx + s * 12, cy + 20, cx + s * 46, cy + 24, '#9a3412', 2)
    return g + '</g>'


def cats():
    body = rect(170, 30, 460, 390, fill='#fef3c7', stroke='#78350f', sw=10, rx=6)
    for (x, y, a) in ((280, 135, -45), (520, 135, 45), (280, 315, -135), (520, 315, 135)):
        body += cat(x, y, a)
    body += circle(400, 225, 30, fill='#fde68a', stroke='#b45309', sw=4) + text(400, 238, '?', 36, '#78350f', weight='bold')
    return svg(body, '#fffbeb')


def photo():
    body = rect(270, 40, 260, 340, fill='#92400e', stroke='#78350f', sw=6, rx=8)
    body += rect(295, 65, 210, 290, fill='#e0e7ff', stroke='#fde68a', sw=6)
    body += circle(400, 175, 52, fill='#475569', stroke='none', sw=0)
    body += path('M 315 355 C 320 260 480 260 485 355 Z', fill='#475569', stroke='none', sw=0)
    body += text(400, 205, '?', 70, '#e0e7ff', weight='bold')
    body += text(400, 425, 'Бул ким?', 30, '#1f2937', weight='bold')
    return svg(body, '#f1f5f9')


PICTURES = {'octopus': octopus, 'pond': pond, 'cats': cats, 'photo': photo}


def render(drawing, dest):
    cairosvg.svg2png(bytestring=drawing.encode(), write_to=dest, output_width=1200, output_height=675)


def build(root):
    folder = os.path.join(root, KEY)
    os.makedirs(folder, exist_ok=True)
    for name in os.listdir(folder):
        os.remove(os.path.join(folder, name))
    singles = [i for i, q in enumerate(QUESTIONS) if q[0] == 'single']
    slots = ([0, 1, 2, 3] * len(singles))[:len(singles)]
    random.Random(KEY).shuffle(slots)
    slot = dict(zip(singles, slots))
    out = []
    for i, (kind, question, answer, explanation, picture, weight) in enumerate(QUESTIONS):
        item = {'type': kind, 'text': question, 'time_limit': TIMES[kind], 'weight': weight,
                'explanation': explanation, 'code': '', 'code_language': '', 'data': {}, 'options': [], 'image': None}
        if kind == 'single':
            assert len(answer) == 4 and len(set(answer)) == 4, question
            others = answer[1:]
            random.Random(hashlib.md5(('%s-%d' % (KEY, i)).encode()).hexdigest()).shuffle(others)
            others.insert(slot[i], answer[0])
            item['options'] = [{'text': o, 'is_correct': o == answer[0]} for o in others]
        elif kind == 'tf':
            item['type'] = 'single'
            item['options'] = [{'text': YES, 'is_correct': answer}, {'text': NO, 'is_correct': not answer}]
        elif kind == 'order':
            item['options'] = [{'text': o, 'is_correct': False} for o in answer]
        elif kind == 'text':
            item['data'] = {'answers': answer, 'tolerance': 0}
        elif kind == 'word':
            item['data'] = {'word': answer}
        if picture:
            name = 'q%02d.png' % (i + 1)
            render(PICTURES[picture](), os.path.join(folder, name))
            item['image'] = name
        out.append(item)
    render(cover(), os.path.join(folder, 'cover.png'))
    meta = {'key': KEY, 'title': TITLE, 'subject': 'Разное', 'theme': 'night', 'description': DESCRIPTION,
            'cover': 'cover.png', 'questions': out}
    with open(os.path.join(folder, 'quiz.json'), 'w', encoding='utf-8') as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    print(KEY, len(out), 'questions,', sum(1 for x in out if x['image']), 'pictures')


if __name__ == '__main__':
    build(sys.argv[1])
