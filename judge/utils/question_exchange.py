"""Questions moved between the parts of the site: from the ORT bank, a card deck or a quiz into a course test
or a quiz.

Each part keeps its own tables; here a question from any of them becomes one plain form (`Item`) that the
others can store. Copies are independent: changing the source later changes nothing in a test already built.
"""
import random
from dataclasses import dataclass, field

from django.db.models import Max
from django.utils.translation import gettext as _

from judge.models import CourseOption, CourseQuestion, QuizOption, QuizQuestion
from judge.utils import ort as ort_logic, ort_bank
from judge.utils.course_logic import normalize
from judge.utils.quiz_game import running_game
from judge.utils.quiz_import import MAX_QUESTIONS as QUIZ_MAX

COURSE_MAX = 100
OPTION_MAX = 300  # the length of an answer option in courses and quizzes
CARD_CHOICES = 4
LIST_MAX = 200


@dataclass
class Item:
    id: int
    text: str
    options: list
    correct: set = field(default_factory=set)
    explanation: str = ''


def ort_items(params, ids=None):
    """Questions of the bank in use, newest first, for the chosen filters."""
    rows = ort_logic.bank(params.get('language') if params.get('language') in ('ru', 'ky') else 'ru')
    if params.get('section'):
        rows = rows.filter(section=params['section'][:10])
    if params.get('topic'):
        rows = rows.filter(topic=params['topic'][:ort_bank.TOPIC_MAX])
    if params.get('checked'):
        rows = rows.filter(verified_at__isnull=False)
    query = params.get('q', '').replace('\x00', '').strip()[:100]
    if query:
        rows = rows.filter(text__icontains=query)
    if ids is not None:
        rows = rows.filter(id__in=ids)
    items = []
    for row in rows.select_related('passage').order_by('section', 'id')[:LIST_MAX]:
        text = row.text
        if row.passage_id:
            # A reading question cannot be answered without its text.
            text = '%s\n\n%s\n\n%s' % (row.passage.title, row.passage.text, row.text)
        items.append(Item(row.id, text, list(row.options), {row.correct}, row.explanation))
    return items


def card_items(deck, ids=None, rng=random):
    """A card becomes a choice: its back against the backs of other cards of the deck."""
    cards = list(deck.cards.all())
    backs = {normalize(c.back): c.back for c in cards}
    items = []
    for card in cards:
        if ids is not None and card.id not in ids:
            continue
        wrong = [back for key, back in backs.items() if key != normalize(card.back)]
        if not wrong:
            continue
        options = rng.sample(wrong, min(CARD_CHOICES - 1, len(wrong)))
        place = rng.randrange(len(options) + 1)
        options.insert(place, card.back)
        items.append(Item(card.id, card.front, options, {place}))
    return items[:deck.MAX_CARDS]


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


def quiz_shape(item):
    """(type, options, right places) a quiz can show: up to four answers with one right, up to six with several."""
    options, correct = list(item.options), set(item.correct)
    if len(correct) == 1:
        right = next(iter(correct))
        if len(options) > 4:
            keep = sorted([right] + [n for n in range(len(options)) if n != right][:3])
            options, correct = [options[n] for n in keep], {keep.index(right)}
        return QuizQuestion.SINGLE, options, correct
    if len(options) > 6:
        return None
    return QuizQuestion.MULTI, options, correct


def add_to_quiz(quiz, items):
    existing = list(quiz.questions.prefetch_related('options'))
    known = {(q.text, tuple(sorted(o.text for o in q.options.all()))) for q in existing}
    order = (quiz.questions.aggregate(m=Max('order'))['m'] or 0) + 1
    added = 0
    for item in items:
        shape = quiz_shape(item)
        if shape is None or len(existing) + added >= QUIZ_MAX or not fits(item, 2000):
            continue
        kind, options, correct = shape
        identity = (item.text, tuple(sorted(options)))
        if identity in known:
            continue
        # Exam questions need more thought than the usual 20 seconds.
        question = QuizQuestion.objects.create(quiz=quiz, order=order + added, type=kind, text=item.text,
                                               explanation=item.explanation[:2000], time_limit=60)
        QuizOption.objects.bulk_create([QuizOption(question=question, order=n, text=text, is_correct=n in correct)
                                        for n, text in enumerate(options)])
        known.add(identity)
        added += 1
    return added, len(items) - added
