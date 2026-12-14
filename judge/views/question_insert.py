"""One page for adding ready questions to a course test or a quiz: pick a source (the ORT bank, a card deck,
a quiz), tick the questions or take some at random."""
import random

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _

from judge.models import Course, CourseBlock, Deck, OrtQuestion, Quiz
from judge.models.ort import ORT_LANGUAGES
from judge.utils import ort as ort_logic, ort_bank, question_exchange as exchange
from judge.views.cards import quiz_key
from judge.views.course import get_course, guard_write
from judge.views.quiz_editor import renumber, touch

RANDOM_MAX = 100


def course_target(request, key, block_id):
    course = get_course(request, key, edit=True)
    block = get_object_or_404(CourseBlock, id=block_id, lesson__course=course, type=CourseBlock.TEST)
    back = '%s#block-%d' % (reverse('course_edit_lesson', args=(course.key, block.lesson_id)), block.id)

    def add(items):
        result = exchange.add_to_course(block, items)
        Course.objects.filter(id=course.id).update(updated=timezone.now())
        return result

    return {'name': '%s: %s' % (course.title, block.title or block.lesson.title), 'back': back, 'add': add,
            'blocked': guard_write(request) if request.method == 'POST' else None}


def quiz_target(request, key):
    quiz = get_object_or_404(Quiz, key=key, is_deleted=False)
    if not quiz.can_edit(request.user):
        raise Http404()

    def add(items):
        result = exchange.add_to_quiz(quiz, items)
        if result[0]:
            renumber(quiz)
            touch(quiz)
        return result

    return {'name': quiz.title, 'back': reverse('quiz_edit', args=(quiz.key,)), 'add': add, 'blocked': None}


def link_key(value):
    return value.strip().rstrip('/').split('/')[-1].split('?')[0][:24]


def source_items(request, source, params, ids=None):
    """(questions of the chosen source, what to tell the user when it cannot be used)."""
    if source == 'ort':
        return exchange.ort_items(params, ids), None
    link = params.get('link', '').replace('\x00', '').strip()[:300]
    if not link:
        return [], None
    if source == 'deck':
        deck = Deck.objects.filter(key=link_key(link), is_deleted=False).first()
        if deck is None or not deck.can_view(request.user):
            return [], _('Набор карточек не найден.')
        items = exchange.card_items(deck, ids)
        return items, None if items or ids is not None else _('В наборе нужны хотя бы два разных ответа.')
    quiz = Quiz.objects.filter(key=quiz_key(link), is_deleted=False).first()
    if quiz is not None and quiz.purpose != Quiz.QUIZ and \
            (not request.user.is_authenticated or quiz.author_id != request.profile.id):
        quiz = None
    if quiz is None or not exchange.may_take_quiz(quiz, request.user):
        return [], _('Викторина не найдена или сейчас недоступна для копирования.')
    items = exchange.quiz_items(quiz, ids)
    return items, None if items or ids is not None else _('В викторине нет вопросов с вариантами ответа.')


def insert(request, target):
    # The bank shows the right answers of the exam questions: it is for those who keep it.
    sources = [('ort', _('Банк вопросов ОРТ'))] if ort_bank.can_manage(request.user) else []
    sources.append(('deck', _('Набор карточек')))
    if target['kind'] == 'course':
        sources.append(('quiz', _('Викторина')))
    params = request.POST if request.method == 'POST' else request.GET
    source = params.get('source') if params.get('source') in dict(sources) else sources[0][0]
    result = None
    if request.method == 'POST':
        if target['blocked']:
            return target['blocked']
        ids = {int(v) for v in request.POST.getlist('pick')[:exchange.LIST_MAX] if v.isdecimal() and len(v) < 10}
        wanted = request.POST.get('random', '')
        if request.POST.get('mode') == 'random' and wanted.isdecimal() and len(wanted) < 5:
            pool, _error = source_items(request, source, params)
            items = random.sample(pool, min(int(wanted), RANDOM_MAX, len(pool)))
        else:
            items = source_items(request, source, params, ids)[0] if ids else []
        with transaction.atomic():
            added, left = target['add'](items)
        result = {'added': added, 'left': left, 'empty': not items}
    items, error = source_items(request, source, params)
    context = {
        'title': _('Добавить готовые вопросы'), 'target': target, 'sources': sources, 'source': source,
        'items': items, 'error': error, 'result': result, 'params': params, 'list_max': exchange.LIST_MAX,
    }
    if source == 'ort':
        language = params.get('language') if params.get('language') in dict(ORT_LANGUAGES) else 'ru'
        topics = OrtQuestion.objects.filter(is_deleted=False, language=language).exclude(topic='')
        if params.get('section'):
            topics = topics.filter(section=params['section'][:10])
        context.update(language=language, languages=ORT_LANGUAGES, sections=ort_logic.sections(),
                       topics=list(topics.order_by('topic').values_list('topic', flat=True).distinct()[:300]))
    return render(request, 'study/question_insert.html', context)


@login_required
def into_course(request, key, block_id):
    target = course_target(request, key, block_id)
    target['kind'] = 'course'
    return insert(request, target)


@login_required
def into_quiz(request, key):
    target = quiz_target(request, key)
    target['kind'] = 'quiz'
    return insert(request, target)
