"""How a mission of «Код Вселенной» is written down.

Texts are pairs (Russian, Kyrgyz). `solution` is the reference program: what the mission expects (output, dates,
drawings, orbits) is what the solution produces in the same scene, so a mission needs no hand-written answers.

check:   numbers, output, date, orbit, drawing, shape, camera, highlight (see resources/games/cosmos/world.js);
         shape is a drawing with random parts: the same number of points and the same picture in coarse cells
require: for, while, if, else, def, return, index, list, tuple, dict, set, class, inherit, try, lambda, input
forbid:  names of functions that must not be called
scene:   date ('2027-01-01 00:00', Osh time), vars (variables given to the program), input (lines input() reads),
         focus (object the camera looks at), observer (star the sky is seen from)
variants: scene fields replaced in each run; the program has to pass all of them
tol:     relative tolerance of `numbers`, `orbit` and `drawing` (default 0.01)
date_tol: days of `date` (default 1)
steps:   step limit of the interpreter for this mission (default 20000, at most 300000)
"""


def text(pair):
    return {'ru': pair[0], 'ky': pair[1]}


def mission(id, title, goal, hints, solution, check, scene=None, variants=None, start='', require=(), forbid=(),
            par=None, tol=None, steps=None, date_tol=None):
    item = {
        'id': id,
        'level': int(id.split('-')[0]),
        'title': text(title),
        'goal': text(goal),
        'hints': [text(hint) for hint in hints],
        'solution': solution.strip('\n') + '\n',
        'check': list(check),
        'scene': scene or {},
        'start': start.strip('\n'),
        'require': list(require),
        'forbid': list(forbid),
    }
    if variants:
        item['variants'] = variants
    if par:
        item['par'] = par
    if tol is not None:
        item['tol'] = tol
    if date_tol is not None:
        item['date_tol'] = date_tol
    if steps:
        item['steps'] = min(int(steps), 300000)
    return item


def level(number, key, title, about, color, icon, real):
    """A level of scale. `real`: how much of it is real data (shown in its card)."""
    return {'number': number, 'key': key, 'title': text(title), 'about': text(about), 'color': color, 'icon': icon,
            'real': text(real)}
