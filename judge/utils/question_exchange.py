"""Questions moved between the parts of the site: from a quiz into a course test.

Each part keeps its own tables; here a question from any of them becomes one plain form (`Item`) that the
others can store. Copies are independent: changing the source later changes nothing in a test already built.
"""
from dataclasses import dataclass, field

from django.db.models import Max
from django.utils.translation import gettext as _

from judge.models import CourseOption, CourseQuestion, QuizQuestion
from judge.utils.quiz_game import running_game

COURSE_MAX = 100
OPTION_MAX = 300  # the length of an answer option in courses and quizzes
LIST_MAX = 200


@dataclass
class Item:
    id: int
    text: str
    options: list
    correct: set = field(default_factory=set)
    explanation: str = ''


def quiz_items(quiz, ids=None):
    """Questions of a quiz with options to choose from; picture questions need their picture and stay."""
    types = (QuizQuestion.SINGLE, QuizQuestion.TRUEFALSE, QuizQuestion.MULTI)
    rows = quiz.questions.filter(type__in=types, image='').prefetch_related('options')
    if ids is not None:
        rows = rows.filter(id__in=ids)
    items = []
    for row in rows:
        options = [o for o in row.options.all() if o.text]
        correct = {n for n, o in enumerate(options) if o.is_correct}
        text = '%s\n\n%s' % (row.text, row.code) if row.code else row.text
        if text.strip() and len(options) >= 2 and correct:
            items.append(Item(row.id, text.strip(), [o.text for o in options], correct, row.explanation))
    return items[:LIST_MAX]


def may_take_quiz(quiz, user):
    """Copying shows the right answers: one's own quiz, or a public one that is not being played right now."""
    if quiz.can_edit(user):
        return True
    return quiz.access == quiz.PUBLIC and not quiz.is_hidden and not quiz.is_deleted and not running_game(quiz)


def fits(item, limit):
    return bool(item.text.strip()) and len(item.text) <= limit and all(len(o) <= OPTION_MAX for o in item.options)


def add_to_course(block, items):
    """(added, left out) of a course test: too long, already there, or no room."""
    existing = list(block.questions.prefetch_related('options'))
    # The untouched question a new test starts with makes way for real ones.
    placeholder = [q for q in existing if len(existing) == 1 and q.text == _('Вопрос') and
                   {o.text for o in q.options.all()} == {_('Верный ответ'), _('Неверный ответ')}]
    known = {(q.text, tuple(sorted(o.text for o in q.options.all()))) for q in existing if q not in placeholder}
    order = (block.questions.aggregate(m=Max('order'))['m'] or 0) + 1
    room = COURSE_MAX - len(existing) + len(placeholder)
    added = 0
    for item in items:
        identity = (item.text, tuple(sorted(item.options)))
        if added >= room or identity in known or not fits(item, 3000):
            continue
        question = CourseQuestion.objects.create(
            block=block, order=order + added, text=item.text, explanation=item.explanation[:2000],
            type=CourseQuestion.MULTI if len(item.correct) > 1 else CourseQuestion.SINGLE)
        CourseOption.objects.bulk_create([CourseOption(question=question, order=n, text=text,
                                                       is_correct=n in item.correct)
                                          for n, text in enumerate(item.options)])
        known.add(identity)
        added += 1
    if added:
        for question in placeholder:
            question.delete()
    return added, len(items) - added
