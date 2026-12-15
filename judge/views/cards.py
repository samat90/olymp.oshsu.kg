"""Flashcard decks: catalog, studying, self-tests and the editor."""
import json
import re

from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from judge.models import Card, CardState, Deck, DeckResult, Quiz
from judge.models.cards import new_deck_key
from judge.utils import achievements, cards as logic, feedback, study
from judge.utils.quiz_game import running_game

PAGE = 24
NEW_DECKS_PER_DAY = 30
TEST_SALT = 'cards.test'
TEST_MAX_AGE = 6 * 3600


def closed(request):
    return study.check_open(request, 'cards', _('Карточки'))


def get_deck(request, key, edit=False):
    deck = get_object_or_404(Deck.objects.select_related('author__user'), key=key)
    if not (deck.can_edit(request.user) if edit else deck.can_view(request.user)):
        raise Http404()
    return deck


def public_decks():
    return Deck.objects.filter(access=Deck.PUBLIC, is_hidden=False, is_deleted=False, cards_count__gt=0) \
        .select_related('author__user')


def catalog(request):
    blocked = closed(request)
    if blocked:
        return blocked
    decks = public_decks()
    query = request.GET.get('q', '').strip()[:100]
    subject = request.GET.get('subject', '').strip()[:60]
    if query:
        decks = decks.filter(Q(title__icontains=query) | Q(description__icontains=query) |
                             Q(subject__icontains=query))
    if subject:
        decks = decks.filter(subject__iexact=subject)
    page = Paginator(decks.order_by('-updated', '-id'), PAGE).get_page(request.GET.get('page'))
    subjects = cache.get('cards:subjects')
    if subjects is None:
        subjects = list(public_decks().exclude(subject='').values('subject').annotate(c=Count('id'))
                        .order_by('-c', 'subject').values_list('subject', flat=True)[:20])
        cache.set('cards:subjects', subjects, 300)
    return render(request, 'cards/catalog.html', {
        'title': _('Карточки'), 'page': page, 'query': query, 'subject': subject, 'subjects': subjects,
    })


@login_required
def my_decks(request):
    blocked = closed(request)
    if blocked:
        return blocked
    profile = request.profile
    mine = Deck.objects.filter(author=profile, is_deleted=False).select_related('author__user').order_by('-updated')
    studied_ids = CardState.objects.filter(profile=profile).values_list('card__deck_id', flat=True).distinct()
    studied = [{'deck': deck, 'progress': logic.deck_progress(profile, deck)}
               for deck in Deck.objects.filter(id__in=list(studied_ids), is_deleted=False)
               .select_related('author__user') if deck.can_view(request.user)]
    studied.sort(key=lambda row: -row['progress']['due'])
    return render(request, 'cards/my.html', {'title': _('Мои карточки'), 'mine': mine, 'studied': studied})


def detail(request, key):
    blocked = closed(request)
    if blocked:
        return blocked
    deck = get_deck(request, key)
    progress = logic.deck_progress(request.profile, deck) if request.user.is_authenticated else None
    return render(request, 'cards/detail.html', {
        'title': deck.title, 'deck': deck, 'progress': progress, 'cards': deck.cards.all(),
        'can_edit': deck.can_edit(request.user),
    })


def learn(request, key):
    blocked = closed(request)
    if blocked:
        return blocked
    deck = get_deck(request, key)
    profile = request.profile if request.user.is_authenticated else None
    batch = [{'id': c.id, 'front': c.front, 'back': c.back} for c in logic.session(profile, deck)]
    return render(request, 'cards/learn.html', {
        'title': deck.title, 'deck': deck, 'batch': json.dumps(batch).replace('<', '\\u003c'), 'count': len(batch),
    })


@require_POST
def review(request, key):
    if not request.user.is_authenticated or \
            (study.disabled_note('cards') and not study.is_study_admin(request.user)):
        return JsonResponse({'ok': False}, status=403)
    deck = get_deck(request, key)
    try:
        data = json.loads(request.body)
        card_id, known = int(data['card']), bool(data['known'])
    except (ValueError, KeyError, TypeError, OverflowError):
        return JsonResponse({'ok': False}, status=400)
    card = get_object_or_404(Card, id=card_id, deck=deck)
    state = logic.review(request.profile, card, known)
    return JsonResponse({'ok': True, 'box': state.box})


@login_required
def test(request, key):
    blocked = closed(request)
    if blocked:
        return blocked
    deck = get_deck(request, key)
    if not deck.cards_count:
        return redirect('deck_detail', deck.key)
    if request.method == 'POST':
        try:
            data = signing.loads(request.POST.get('token', ''), salt=TEST_SALT, max_age=TEST_MAX_AGE)
            if data['deck'] != deck.id or data['user'] != request.profile.id:
                raise signing.BadSignature()
        except (signing.BadSignature, KeyError):
            return redirect('deck_test', deck.key)
        questions = data['questions']
        answers = {str(n): request.POST.get('q%d' % n, '') for n in range(len(questions))}
        score, details = logic.grade_test(deck, questions, answers)
        # A test sent twice (back button, double tap) is counted once: the unique number settles a race.
        item, _created = DeckResult.objects.get_or_create(
            nonce=data['nonce'], defaults={'profile': request.profile, 'deck': deck, 'score': score,
                                           'total': len(details), 'details': details})
        achievements.forget(request.profile.id)
        return redirect('deck_result', deck.key, item.id)
    typed = request.GET.get('mode') == 'type'
    questions = logic.build_test(deck, typed=typed)
    cards = {c.id: c for c in deck.cards.filter(id__in=[q['card'] for q in questions])}
    token = signing.dumps({'deck': deck.id, 'user': request.profile.id, 'questions': questions,
                           'nonce': new_deck_key()}, salt=TEST_SALT, compress=True)
    return render(request, 'cards/test.html', {
        'title': deck.title, 'deck': deck, 'token': token,
        'questions': [{'front': cards[q['card']].front, 'options': q['options']} for q in questions],
    })


@login_required
def result(request, key, result_id):
    deck = get_deck(request, key)
    item = get_object_or_404(DeckResult, id=result_id, deck=deck, profile=request.profile)
    return render(request, 'cards/result.html', {'title': _('Результат теста'), 'deck': deck, 'result': item})


def settings_from(post, deck):
    deck.title = post.get('title', '').strip()[:120]
    deck.description = post.get('description', '').strip()[:2000]
    deck.subject = post.get('subject', '').strip()[:60]
    language = post.get('language')
    if language in dict(Deck.LANGUAGES):
        deck.language = language
    access = post.get('access')
    if access in dict(Deck.ACCESS):
        deck.access = access


@login_required
def new_deck(request):
    blocked = closed(request)
    if blocked:
        return blocked
    language = (request.LANGUAGE_CODE or 'ru')[:2]
    deck = Deck(author=request.profile, language=language if language in dict(Deck.LANGUAGES) else 'ru')
    error = None
    text = ''
    if request.method == 'POST':
        settings_from(request.POST, deck)
        text = request.POST.get('bulk', '')[:200000]
        counter = 'cards:new:%d:%s' % (request.profile.id, study.today())
        if not deck.title:
            error = _('Введите название.')
        elif (cache.get(counter) or 0) >= NEW_DECKS_PER_DAY:
            error = _('Слишком много новых наборов за день. Попробуйте завтра.')
        else:
            pairs, bad = logic.parse_lines(text)
            with transaction.atomic():
                deck.key = new_deck_key()
                deck.save()
                logic.add_cards(deck, pairs)
            cache.add(counter, 0, 86400)
            cache.incr(counter)
            feedback.saved(request)
            if pairs and not bad:
                return redirect('deck_detail', deck.key)
            return redirect('deck_edit', deck.key)
    return render(request, 'cards/new.html', {'title': _('Новый набор карточек'), 'deck': deck, 'error': error,
                                              'bulk': text})


def quiz_key(value):
    """A quiz key from a key or a link to the quiz."""
    found = re.search(r'/quiz/([A-Za-z0-9_-]+)', value)
    return found.group(1) if found else value.strip().strip('/')


def may_copy(quiz, user):
    """An import shows the right answers, so it follows the rule for copying a quiz: one's own or a public one."""
    if quiz.can_edit(user):
        return True
    return quiz.access == Quiz.PUBLIC and not quiz.is_hidden and not running_game(quiz)


def save_cards(deck, post):
    changed = []
    for card in deck.cards.all():
        if post.get('delete_%d' % card.id):
            card.delete()
            continue
        front = post.get('front_%d' % card.id, card.front).strip()[:1000]
        back = post.get('back_%d' % card.id, card.back).strip()[:1000]
        if front and back and (front, back) != (card.front, card.back):
            card.front, card.back = front, back
            changed.append(card)
    if changed:
        Card.objects.bulk_update(changed, ['front', 'back'])


@login_required
def edit(request, key):
    blocked = closed(request)
    if blocked:
        return blocked
    deck = get_deck(request, key, edit=True)
    message = error = None
    bulk = ''
    if request.method == 'POST':
        old_title = deck.title
        settings_from(request.POST, deck)
        deck.title = deck.title or old_title
        with transaction.atomic():
            deck.save()
            save_cards(deck, request.POST)
            pairs, bad = logic.parse_lines(request.POST.get('bulk', '')[:200000])
            added = logic.add_cards(deck, pairs)
            bulk = '\n'.join(bad)
            if bad:
                error = _('Строки без « - » остались в поле ниже.')
            wanted = request.POST.get('quiz', '').strip()[:200]
            if wanted:
                quiz = Quiz.objects.filter(key=quiz_key(wanted), is_deleted=False).first()
                if quiz is not None and quiz.purpose != Quiz.QUIZ and quiz.author_id != request.profile.id:
                    quiz = None
                if quiz is None or not may_copy(quiz, request.user):
                    error = _('Викторина не найдена.')
                else:
                    added += logic.add_cards(deck, logic.cards_from_quiz(quiz))
        message = _('Сохранено.')
        if added:
            message = '%s %s %d' % (message, _('Добавлено карточек:'), added)
    return render(request, 'cards/edit.html', {
        'title': deck.title, 'deck': deck, 'cards': deck.cards.all(), 'message': message, 'error': error,
        'bulk': bulk,
    })


@login_required
@require_POST
def delete(request, key):
    deck = get_deck(request, key, edit=True)
    # Kept in the database (results of tests stay), only gone from the site.
    deck.is_deleted = True
    deck.save(update_fields=['is_deleted', 'updated'])
    feedback.deleted(request)
    return redirect('deck_my')
