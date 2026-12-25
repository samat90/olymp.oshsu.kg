"""One page for adding ready questions from a quiz to a course test: tick the questions or take some at random."""
import random
import re

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _

from judge.models import Course, CourseBlock, Quiz
from judge.utils import question_exchange as exchange
from judge.views.course import get_course, guard_write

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


def quiz_key(value):
    """A quiz key from a key or a link to the quiz."""
    found = re.search(r'/quiz/([A-Za-z0-9_-]+)', value)
    return found.group(1) if found else value.strip().strip('/')


def source_items(request, params, ids=None):
    """(questions of the quiz, what to tell the user when it cannot be used)."""
    link = params.get('link', '').replace('\x00', '').strip()[:300]
    if not link:
        return [], None
    quiz = Quiz.objects.filter(key=quiz_key(link), is_deleted=False).first()
    if quiz is not None and quiz.purpose != Quiz.QUIZ and \
            (not request.user.is_authenticated or quiz.author_id != request.profile.id):
        quiz = None
    if quiz is None or not exchange.may_take_quiz(quiz, request.user):
        return [], _('Викторина не найдена или сейчас недоступна для копирования.')
    items = exchange.quiz_items(quiz, ids)
    return items, None if items or ids is not None else _('В викторине нет вопросов с вариантами ответа.')


def insert(request, target):
    params = request.POST if request.method == 'POST' else request.GET
    result = None
    if request.method == 'POST':
        if target['blocked']:
            return target['blocked']
        ids = {int(v) for v in request.POST.getlist('pick')[:exchange.LIST_MAX] if v.isdecimal() and len(v) < 10}
        wanted = request.POST.get('random', '')
        if request.POST.get('mode') == 'random' and wanted.isdecimal() and len(wanted) < 5:
            pool, _error = source_items(request, params)
            items = random.sample(pool, min(int(wanted), RANDOM_MAX, len(pool)))
        else:
            items = source_items(request, params, ids)[0] if ids else []
        with transaction.atomic():
            added, left = target['add'](items)
        result = {'added': added, 'left': left, 'empty': not items}
    items, error = source_items(request, params)
    context = {
        'title': _('Добавить готовые вопросы'), 'target': target,
        'items': items, 'error': error, 'result': result, 'params': params, 'list_max': exchange.LIST_MAX,
    }
    return render(request, 'study/question_insert.html', context)


@login_required
def into_course(request, key, block_id):
    return insert(request, course_target(request, key, block_id))
