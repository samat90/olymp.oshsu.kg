"""How a level is written down.

Texts are pairs (Russian, Kyrgyz). `solution` is the reference program: the expected drawing, output, notes
and so on are what it produces, so a level needs no hand-written answers.

check:   flag, coins, output, say, trail, colors, notes, stamps
require: for, while, if, else, def, return, index, list, tuple, dict, set, class, inherit, try, lambda, input
forbid:  names of functions that must not be called
view:    blocks (starts with blocks), both (starts with code), code (typing only)
scene:   map (. empty, # rock, * coin, x trap, F flag, S start) or width/height/start; dir (0 east, 90 south),
         pen, hero, background, vars (variables given to the program), input (the lines input() reads)
variants: scene fields replaced in each run; the program has to pass all of them

Names in programs are English, as in real Python. The variables of the first version had Russian names:
LEGACY keeps them working for solutions saved then.
"""

LEGACY = {
    'names': 'имена', 'prizes': 'призы', 'steps': 'шаги', 'numbers': 'числа', 'scores': 'очки', 'word': 'слово',
    'melody': 'мелодия', 'pairs': 'пары', 'secret': 'секрет', 'votes': 'голоса', 'number': 'число', 'light': 'свет',
    'score': 'балл',
}


def legacy_names(scene, variants):
    used = set()
    for part in [scene] + list(variants or []):
        used.update(part.get('vars', {}))
    return {LEGACY[name]: name for name in sorted(used) if name in LEGACY}


def text(pair):
    return {'ru': pair[0], 'ky': pair[1]}


def level(id, title, goal, hints, solution, check, scene=None, variants=None, blocks=(), view='blocks',
          start='', require=(), forbid=(), par=None):
    item = {
        'id': id,
        'world': int(id.split('-')[0]),
        'title': text(title),
        'goal': text(goal),
        'hints': [text(hint) for hint in hints],
        'solution': solution.strip('\n') + '\n',
        'check': list(check),
        'scene': scene or {},
        'blocks': list(blocks),
        'view': view,
        'start': start.strip('\n'),
        'require': list(require),
        'forbid': list(forbid),
    }
    if variants:
        item['variants'] = variants
    if int(id.split('-')[0]) <= 6:
        old = legacy_names(item['scene'], variants)
        if old:
            item['scene'] = dict(item['scene'], legacy=old)
    if par:
        item['par'] = par
    return item


def world(number, title, about, color, icon):
    return {'number': number, 'title': text(title), 'about': text(about), 'color': color, 'icon': icon}
