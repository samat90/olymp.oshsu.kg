"""A fixed mixed order of answer options, so the right answer does not always stand in the same place.

In one test the right answers of single-choice questions are spread evenly over the places (A, B, C, D), in an
order that looks random. The order depends only on the texts of the test's questions and options: the course
loader and the data migration get the same order for the same test, whatever order the options had before, and a
reload of unchanged content keeps the options as they are.
"""
import hashlib

SINGLE = 'single'
MULTI = 'multi'


def _digest(*parts):
    return hashlib.sha256('\x1f'.join(str(p) for p in parts).encode('utf-8')).digest()


def block_orders(questions):
    """New option orders for the questions of one test.

    `questions` are (type, text, option texts, indexes of the right options). The result has, for each question,
    the option indexes in their new order, or None when the order stays (number and text answers).
    """
    keys = [_digest(text, *sorted(options)) for _, text, options, _ in questions]
    result = [None] * len(questions)

    def mixed(i, indexes):
        # By the texts, not the places: the same options in any order come out in the same order.
        options = questions[i][2]
        return sorted(indexes, key=lambda j: (_digest(keys[i].hex(), options[j]), j))

    singles = [i for i, (kind, _, options, right) in enumerate(questions)
               if kind == SINGLE and len(options) > 1 and len(right) == 1]
    singles.sort(key=lambda i: keys[i])
    offset = keys[singles[0]][0] if singles else 0
    for rank, i in enumerate(singles):
        options, right = questions[i][2], next(iter(questions[i][3]))
        place = (rank + offset) % len(options)
        others = mixed(i, [j for j in range(len(options)) if j != right])
        result[i] = others[:place] + [right] + others[place:]
    for i, (kind, _, options, _) in enumerate(questions):
        if result[i] is None and kind in (SINGLE, MULTI):
            result[i] = mixed(i, range(len(options)))
    return result


def shuffled(items, seed):
    """The items in an order fixed by the seed (the same learner sees the same order on every visit)."""
    return sorted(items, key=lambda item: _digest(seed, getattr(item, 'id', item)))
