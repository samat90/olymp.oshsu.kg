"""ORT preparation: the section page, practice and mock tests, review of mistakes, question of the day."""
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db.models import Count
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from judge.models import OrtAttempt, OrtDayAnswer
from judge.models.ort import ORT_LANGUAGES
from judge.utils import ort as logic, ort_bank, study

ATTEMPTS_PER_DAY = 100
LETTERS = {'ru': 'АБВГДЕ', 'ky': 'АБВГДЕ'}


def closed(request):
    return study.check_open(request, 'ort', _('Подготовка к ОРТ'))


def test_language(request):
    """The language of the questions: chosen on the page and remembered; Kyrgyz site users start in Kyrgyz."""
    wanted = request.GET.get('lang') or request.POST.get('lang')
    if wanted in dict(ORT_LANGUAGES):
        request.session['ort_language'] = wanted
        return wanted
    return request.session.get('ort_language') or ('ky' if request.LANGUAGE_CODE.startswith('ky') else 'ru')


def home(request):
    blocked = closed(request)
    if blocked:
        return blocked
    language = test_language(request)
    topics = {}
    rows = logic.bank(language).values('section', 'topic').annotate(c=Count('id')).order_by('section', 'topic')
    counts = {}
    for row in rows:
        counts[row['section']] = counts.get(row['section'], 0) + row['c']
        if row['topic']:
            topics.setdefault(row['section'], []).append(row['topic'])
    stats, history, running, mine_context = {}, [], None, None
    if request.user.is_authenticated:
        logic.finish_expired(request.profile)
        stats = {row['key']: row for row in logic.section_stats(request.profile, language)}
        mine = OrtAttempt.objects.filter(profile=request.profile)
        history = list(mine.filter(finished__isnull=False).order_by('-finished')[:5])
        running = mine.filter(finished__isnull=True, kind=OrtAttempt.MOCK, language=language).first()
        mistakes, found = logic.study_state(request.profile, language)
        mine_context = {'mistakes': len(mistakes), 'weak': [t for t in found if t['weak']][:3],
                        'unfinished': logic.unfinished_practice(request.profile, language)}
    visible = logic.sections()
    sections = [{'key': s.key, 'name': s.name, 'count': counts.get(s.key, 0), 'topics': topics.get(s.key, []),
                 'stat': stats.get(s.key)} for s in visible]
    for item in history:
        item.approximate = logic.approximate_score(item)
    return render(request, 'ort/home.html', {
        'title': _('Подготовка к ОРТ'), 'language': language, 'languages': ORT_LANGUAGES, 'sections': sections,
        'history': history, 'running': running, 'section_names': logic.section_names(), 'mine': mine_context,
        'mock_total': sum(min(n, counts.get(s, 0)) for s, n in logic.mock_plan()),
        'mock_minutes': logic.mock_minutes(), 'day': day_context(request, language),
        'can_manage': ort_bank.can_manage(request.user),
    })


CHART_WIDTH, CHART_HEIGHT = 600, 200
CHART_LEFT, CHART_PAD = 36, 12


def chart(history):
    """Places of the points of the score chart; the line goes from 0 to 100 per cent of right answers."""
    if len(history) < 2:
        return None
    step = (CHART_WIDTH - CHART_LEFT - CHART_PAD) / (len(history) - 1)
    height = CHART_HEIGHT - 2 * CHART_PAD

    def y(percent):
        return round(CHART_PAD + height * (100 - percent) / 100, 1)

    points = [{'x': round(CHART_LEFT + n * step, 1), 'y': y(item.percent), 'attempt': item}
              for n, item in enumerate(history)]
    return {'width': CHART_WIDTH, 'height': CHART_HEIGHT, 'left': CHART_LEFT, 'points': points,
            'line': ' '.join('%s,%s' % (p['x'], p['y']) for p in points),
            'grid': [{'value': value, 'y': y(value)} for value in (0, 50, 100)]}


@login_required
def progress(request):
    blocked = closed(request)
    if blocked:
        return blocked
    language = test_language(request)
    logic.finish_expired(request.profile)
    history = logic.score_history(request.profile, language)
    mocks = [item for item in history if item.approximate]
    mistakes, topics = logic.study_state(request.profile, language)
    return render(request, 'ort/progress.html', {
        'title': _('Мой прогресс'), 'language': language, 'languages': ORT_LANGUAGES, 'chart': chart(history),
        'history': history[::-1], 'section_names': logic.section_names(),
        'stats': logic.section_stats(request.profile, language), 'topics': topics, 'mistakes': len(mistakes),
        'weak': [t for t in topics if t['weak']],
        'last_mock': mocks[-1] if mocks else None,
        'change': mocks[-1].approximate - mocks[-2].approximate if len(mocks) > 1 else None,
        'best_mock': max((item.approximate for item in mocks), default=None),
    })


def day_context(request, language):
    question = logic.question_of_day(language)
    if question is None:
        return None
    answer = None
    if request.user.is_authenticated:
        answer = OrtDayAnswer.objects.filter(profile=request.profile, date=study.today()).select_related(
            'question').first()
        if answer:
            question = answer.question
    return {'question': question, 'answer': answer}


@login_required
@require_POST
def day_answer(request):
    blocked = closed(request)
    if blocked:
        return blocked
    language = test_language(request)
    question = logic.question_of_day(language)
    value = request.POST.get('answer', '')
    if question is not None and len(value) < 3 and value.isdecimal() and int(value) < len(question.options):
        # An old tab may send yesterday's question: only today's counts.
        if request.POST.get('question') == str(question.id):
            logic.answer_day(request.profile, question, int(value))
    return redirect('ort_home')


@login_required
@require_POST
def start(request):
    blocked = closed(request)
    if blocked:
        return blocked
    language = test_language(request)
    kind = request.POST.get('kind')
    section = request.POST.get('section', '')
    keys = {s.key for s in logic.sections()}
    if kind not in dict(OrtAttempt.KINDS) or (kind == OrtAttempt.TRAIN and section not in keys):
        return redirect('ort_home')
    if kind != OrtAttempt.TRAIN:
        section = ''
    counter = 'ort:start:%d:%s' % (request.profile.id, study.today())
    if (cache.get(counter) or 0) >= ATTEMPTS_PER_DAY:
        return study.closed_page(request, _('Подготовка к ОРТ'), _('На сегодня слишком много попыток.'))
    logic.finish_expired(request.profile)
    attempt = logic.start(request.profile, kind, language, section, request.POST.get('topic', '')[:60])
    if attempt is None:
        note = {OrtAttempt.FIX: _('Ошибок для повторения нет. Отличная работа!'),
                OrtAttempt.WEAK: _('Слабых тем пока нет: пройдите ещё несколько тренировок.')}.get(
            kind, _('Вопросов по этому разделу пока нет.'))
        return study.closed_page(request, _('Подготовка к ОРТ'), note, status=200)
    cache.add(counter, 0, 86400)
    cache.incr(counter)
    return redirect('ort_attempt', attempt.id)


def own_attempt(request, attempt_id):
    return get_object_or_404(OrtAttempt, id=attempt_id, profile=request.profile)


def with_headings(questions):
    """Rows for the template: where a new section or a new reading text starts."""
    rows, section, passage, names = [], None, None, logic.section_names()
    for number, question in enumerate(questions, 1):
        rows.append({
            'number': number, 'question': question,
            'heading': names.get(question.section, question.section) if question.section != section else None,
            'passage': question.passage if question.passage_id and question.passage_id != passage else None,
        })
        section, passage = question.section, question.passage_id
    return rows


@login_required
def attempt_page(request, attempt_id):
    blocked = closed(request)
    if blocked:
        return blocked
    attempt = own_attempt(request, attempt_id)
    if request.method == 'POST':
        logic.save_answers(attempt, request.POST)
        logic.finish(attempt)
        return redirect('ort_result', attempt.id)
    if attempt.finished:
        return redirect('ort_result', attempt.id)
    if not logic.accepts_answers(attempt):
        logic.finish(attempt)
        return redirect('ort_result', attempt.id)
    left = None
    if attempt.deadline:
        left = max(int((attempt.deadline - timezone.now()).total_seconds()), 0)
    rows = with_headings(logic.questions_of(attempt))
    for row in rows:
        row['chosen'] = attempt.answers.get(str(row['question'].id))
    return render(request, 'ort/attempt.html', {
        'title': attempt.get_kind_display(), 'attempt': attempt, 'rows': rows, 'left': left,
        'letters': LETTERS[attempt.language],
    })


@require_POST
def save_answer(request, attempt_id):
    """Saves one answer while the test goes on, so a closed tab or a lost connection loses nothing."""
    if not request.user.is_authenticated:
        return JsonResponse({'ok': False}, status=403)
    attempt = own_attempt(request, attempt_id)
    if not logic.accepts_answers(attempt):
        return JsonResponse({'ok': False, 'finished': True}, status=409)
    if not logic.read_answers(attempt, request.POST):
        return JsonResponse({'ok': False}, status=400)
    if not logic.save_answers(attempt, request.POST):
        return JsonResponse({'ok': False, 'finished': True}, status=409)
    return JsonResponse({'ok': True})


@login_required
def result(request, attempt_id):
    blocked = closed(request)
    if blocked:
        return blocked
    attempt = own_attempt(request, attempt_id)
    if not attempt.finished:
        raise Http404()
    rows = with_headings(logic.questions_of(attempt))
    for row in rows:
        row['chosen'] = attempt.answers.get(str(row['question'].id))
        row['right'] = row['chosen'] == row['question'].correct
    only_wrong = request.GET.get('show') == 'wrong'
    names = logic.section_names()
    sections = [{'name': name, 'right': attempt.by_section[key][0], 'total': attempt.by_section[key][1]}
                for key, name in names.items() if key in attempt.by_section]
    return render(request, 'ort/result.html', {
        'title': _('Результат'), 'attempt': attempt, 'rows': rows, 'only_wrong': only_wrong, 'sections': sections,
        'approximate': logic.approximate_score(attempt), 'letters': LETTERS[attempt.language],
        'topic_name': names.get(attempt.section),
    })
