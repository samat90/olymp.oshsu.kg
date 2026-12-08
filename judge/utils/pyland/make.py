"""How a level is written down.

Texts are pairs (Russian, Kyrgyz). `solution` is the reference program: the expected drawing, output, notes
and so on are what it produces, so a level needs no hand-written answers.

check:   flag, coins, output, say, trail, colors, notes, stamps
require: for, while, if, else, def, return, index, list
forbid:  names of functions that must not be called
view:    blocks (starts with blocks), both (starts with code), code (typing only)
scene:   map (. empty, # rock, * coin, x trap, F flag, S start) or width/height/start; dir (0 east, 90 south),
         pen, hero, background, vars (variables given to the program)
variants: scene fields replaced in each run; the program has to pass all of them
"""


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
    if par:
        item['par'] = par
    return item


def world(number, title, about, color, icon):
    return {'number': number, 'title': text(title), 'about': text(about), 'color': color, 'icon': icon}
