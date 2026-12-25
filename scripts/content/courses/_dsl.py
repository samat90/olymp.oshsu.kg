"""Helpers shared by the course files (loaded into every course.py and m*.py by load_courses)."""


def Q(text, options, answer, expl, code=None, type=None, topic=None, level=None):
    """A test question. `answer` is an index, or a list of indexes for several correct options. A question of a
    bank may name its topic and level (easy, medium, hard)."""
    q = {'text': text, 'options': list(options), 'answer': answer, 'expl': expl}
    if code:
        q['code'] = code
    if topic:
        q['topic'] = topic
    if level:
        q['level'] = level
    if type:
        q['type'] = type
    elif isinstance(answer, list):
        q['type'] = 'multi'
    return q


def QN(text, number, expl, code=None, topic=None, level=None):
    """A question answered with a number."""
    return Q(text, [str(number)], 0, expl, code, type='number', topic=topic, level=level)


def QT(text, answers, expl, code=None, topic=None, level=None):
    """A question answered with a short text (any of the accepted answers)."""
    return Q(text, answers, 0, expl, code, type='text', topic=topic, level=level)


def video(video_id, title, text=''):
    return {'type': 'video', 'title': title, 'video': 'https://www.youtube.com/watch?v=' + video_id, 'text': text}


def pair(title, theory, pitfalls, questions, videos=(), practice='', problems=(), task=None, short=None,
         test_title='Проверьте себя'):
    """A theory lesson (text, mistakes, videos, test) and a practice lesson (problems and a task)."""
    blocks = [{'type': 'text', 'text': theory}, {'type': 'text', 'title': 'Типичные ошибки', 'text': pitfalls}]
    blocks += [video(*v) for v in videos]
    blocks.append({'type': 'test', 'title': test_title, 'questions': questions})
    practice_blocks = []
    if practice:
        practice_blocks.append({'type': 'text', 'text': practice})
    for code, hint in problems:
        practice_blocks.append({'type': 'problem', 'code': code, 'text': hint})
    if task:
        practice_blocks.append({'type': 'assignment', 'title': task[0], 'points': 10, 'text': task[1]})
    return [{'title': title, 'blocks': blocks},
            {'title': 'Практика: ' + (short or title[0].lower() + title[1:]), 'required': False,
             'blocks': practice_blocks}]


def module(title, lessons, period=0):
    return {'title': title, 'lessons': lessons, 'period': period}


def task(work, title, text, points=10):
    """A written or practical task: `work` is class, practice, home or check."""
    return {'type': 'assignment', 'work': work, 'title': title, 'text': text, 'points': points}


def school(title, kind, know, can, theory, classwork, practice, homework, questions, problems=(), hw_problems=(),
           mistakes=''):
    """One school lesson (one hour). `kind`, `know`, `can` and the homework go to the calendar plan."""
    work = 'check' if kind == 'контрольная работа' else 'test'
    blocks = [{'type': 'text', 'text': theory}]
    if mistakes:
        blocks.append({'type': 'text', 'title': 'Типичные ошибки', 'text': mistakes})
    if classwork:
        blocks.append(task('check' if work == 'check' else 'class', 'Классная работа', classwork))
    if practice:
        blocks.append(task('check' if work == 'check' else 'practice', 'Практическая работа', practice))
    blocks += [{'type': 'problem', 'code': code, 'text': hint, 'work': 'practice'} for code, hint in problems]
    if homework:
        blocks.append(task('home', 'Домашнее задание', homework))
    blocks += [{'type': 'problem', 'code': code, 'text': hint, 'work': 'home'} for code, hint in hw_problems]
    blocks.append({'type': 'test', 'work': work, 'questions': questions,
                   'title': 'Контрольный тест' if work == 'check' else 'Проверь себя'})
    return {'title': title, 'blocks': blocks,
            'plan': {'type': kind, 'know': know, 'can': can, 'homework': homework}}
