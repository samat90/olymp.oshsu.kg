"""Spaced repetition (Leitner boxes), self-tests and card lists typed as text."""
import datetime
import random

from django.db.models import Count, Q
from django.utils import timezone

from judge.models import Card, CardState, DeckResult, QuizQuestion
from judge.utils.course_logic import normalize

# Days until the next review after a card reaches each box.
INTERVALS = (0, 1, 3, 7, 16, 35)
KNOWN_BOX = 3
AGAIN_MINUTES = 10
SESSION_SIZE = 20
TEST_SIZE = 20
CHOICES = 4
# The first separator found in a line splits it into the two sides.
SEPARATORS = ('\t', ' — ', ' – ', ' - ', ' = ')


def review(profile, card, known, now=None):
    """Moves a card up one box when the user knew it, back to the start when not."""
    now = now or timezone.now()
    state, _created = CardState.objects.get_or_create(profile=profile, card=card, defaults={'due': now})
    state.reviews += 1
    if known:
        state.correct += 1
        state.box = min(state.box + 1, len(INTERVALS) - 1)
        state.due = now + datetime.timedelta(days=INTERVALS[state.box])
    else:
        state.box = 0
        state.due = now + datetime.timedelta(minutes=AGAIN_MINUTES)
    state.save()
    return state


def session(profile, deck, size=SESSION_SIZE, now=None):
    """Cards to study now: those whose time has come, then new ones. Guests get a shuffled set."""
    cards = list(deck.cards.all())
    if profile is None:
        random.shuffle(cards)
        return cards[:size]
    now = now or timezone.now()
    states = dict(CardState.objects.filter(profile=profile, card__deck=deck).values_list('card_id', 'due'))
    due = sorted((c for c in cards if c.id in states and states[c.id] <= now), key=lambda c: states[c.id])
    new = [c for c in cards if c.id not in states]
    return (due + new)[:size]


def deck_progress(profile, deck):
    now = timezone.now()
    data = CardState.objects.filter(profile=profile, card__deck=deck).aggregate(
        seen=Count('id'), known=Count('id', filter=Q(box__gte=KNOWN_BOX)), due=Count('id', filter=Q(due__lte=now)))
    new = max(deck.cards_count - data['seen'], 0)
    best = None
    for result in DeckResult.objects.filter(profile=profile, deck=deck).only('score', 'total'):
        if best is None or result.percent > best:
            best = result.percent
    return {'seen': data['seen'], 'known': data['known'], 'due': data['due'] + new, 'best': best,
            'percent': round(100 * data['known'] / deck.cards_count) if deck.cards_count else 0}


def build_test(deck, typed=False, size=TEST_SIZE):
    """Questions for a self-test: [{'card': id, 'options': [text, ...] or None}]."""
    cards = list(deck.cards.all())
    backs = list(dict.fromkeys(c.back for c in cards))
    chosen = random.sample(cards, min(size, len(cards)))
    questions = []
    for card in chosen:
        options = None
        if not typed:
            wrong = [b for b in backs if normalize(b) != normalize(card.back)]
            if wrong:
                options = random.sample(wrong, min(CHOICES - 1, len(wrong))) + [card.back]
                random.shuffle(options)
        questions.append({'card': card.id, 'options': options})
    return questions


def accepted(back):
    """Several accepted typed answers are separated by a semicolon."""
    return {normalize(part).rstrip('.') for part in [back] + back.split(';')} - {''}


def grade_test(deck, questions, answers):
    """(score, details) where details lists every question with the given and the right answer."""
    cards = {c.id: c for c in Card.objects.filter(deck=deck, id__in=[q['card'] for q in questions])}
    score = 0
    details = []
    for number, question in enumerate(questions):
        card = cards.get(question['card'])
        if card is None:
            continue
        given = (answers.get(str(number)) or '').strip()[:1000]
        options = question['options']
        if options is None:
            right = normalize(given).rstrip('.') in accepted(card.back)
        else:
            if given.isdecimal() and int(given) < len(options):
                given = options[int(given)]
            else:
                given = ''
            right = bool(given) and normalize(given) == normalize(card.back)
        score += right
        details.append({'front': card.front, 'back': card.back, 'given': given, 'right': right})
    return score, details


def parse_lines(text):
    """Cards typed one per line as "question - answer"; returns (cards, lines that could not be split)."""
    cards, bad = [], []
    for line in (text or '').splitlines():
        line = line.strip()
        if not line:
            continue
        for separator in SEPARATORS:
            front, found, back = line.partition(separator)
            if found and front.strip() and back.strip():
                cards.append((front.strip()[:1000], back.strip()[:1000]))
                break
        else:
            bad.append(line)
    return cards, bad


def cards_from_quiz(quiz):
    """Questions of a quiz that make sense as cards: the question in front, the right answers behind."""
    types = (QuizQuestion.SINGLE, QuizQuestion.MULTI, QuizQuestion.TEXT, QuizQuestion.TRUEFALSE)
    result = []
    for question in quiz.questions.filter(type__in=types).prefetch_related('options'):
        answers = [o.text for o in question.options.all()
                   if (o.is_correct or question.type == QuizQuestion.TEXT) and o.text]
        front = question.text
        if question.code:
            front = '%s\n\n%s' % (front, question.code)
        # A picture question cannot be answered from the text alone.
        if front.strip() and answers and not question.image:
            result.append((front.strip()[:1000], '; '.join(answers)[:1000]))
    return result


def add_cards(deck, pairs):
    """Appends cards up to the deck limit; returns how many were added."""
    start = deck.cards.count()
    pairs = pairs[:max(deck.MAX_CARDS - start, 0)]
    Card.objects.bulk_create([Card(deck=deck, order=start + n, front=front, back=back)
                              for n, (front, back) in enumerate(pairs)])
    deck.recount()
    return len(pairs)
