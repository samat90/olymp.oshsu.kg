"""ORT preparation: the section page, practice and mock tests, review of mistakes, question of the day."""
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db.models import Count
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from judge.models import OrtAttempt, OrtDayAnswer, OrtQuestion
from judge.models.ort import ORT_LANGUAGES, SECTION_NAMES, SECTIONS
from judge.utils import ort as logic, study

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
    stats, history, running = {}, [], None
    if request.user.is_authenticated:
        logic.finish_expired(request.profile)
        stats = {row['key']: row for row in logic.section_stats(request.profile, language)}
        mine = OrtAttempt.objects.filter(profile=request.profile)
        history = list(mine.filter(finished__isnull=False).order_by('-finished')[:10])
        running = mine.filter(finished__isnull=True, kind=OrtAttempt.MOCK, language=language).first()
    sections = [{'key': key, 'name': name, 'count': counts.get(key, 0), 'topics': topics.get(key, []),
                 'stat': stats.get(key)} for key, name in SECTIONS]
    for item in history:
        item.approximate = logic.approximate_score(item)
    return render(request, 'ort/home.html', {
        'title': _('Подготовка к ОРТ'), 'language': language, 'languages': ORT_LANGUAGES, 'sections': sections,
        'history': history, 'running': running, 'section_names': SECTION_NAMES,
        'mock_total': sum(min(n, counts.get(s, 0)) for s, n in logic.MOCK_PLAN), 'mock_minutes': logic.MOCK_MINUTES,
        'day': day_context(request, language),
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
    if question is not None and value.isdecimal() and int(value) < len(question.options):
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
    if kind not in dict(OrtAttempt.KINDS) or (kind == OrtAttempt.TRAIN and section not in SECTION_NAMES):
        return redirect('ort_home')
    if kind == OrtAttempt.MOCK:
        section = ''
    counter = 'ort:start:%d:%s' % (request.profile.id, study.today())
    if (cache.get(counter) or 0) >= ATTEMPTS_PER_DAY:
        return study.closed_page(request, _('Подготовка к ОРТ'), _('На сегодня слишком много попыток.'))
    logic.finish_expired(request.profile)
    attempt = logic.start(request.profile, kind, language, section, request.POST.get('topic', '')[:60])
    if attempt is None:
        return study.closed_page(request, _('Подготовка к ОРТ'), _('Вопросов по этому разделу пока нет.'), status=200)
    cache.add(counter, 0, 86400)
    cache.incr(counter)
    return redirect('ort_attempt', attempt.id)


def own_attempt(request, attempt_id):
    return get_object_or_404(OrtAttempt, id=attempt_id, profile=request.profile)


def with_headings(questions):
    """Rows for the template: where a new section or a new reading text starts."""
    rows, section, passage = [], None, None
    for number, question in enumerate(questions, 1):
        rows.append({
            'number': number, 'question': question,
            'heading': SECTION_NAMES[question.section] if question.section != section else None,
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
        if logic.accepts_answers(attempt):
            attempt.answers = dict(attempt.answers, **logic.read_answers(attempt, request.POST))
            attempt.save(update_fields=['answers'])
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
    answers = logic.read_answers(attempt, request.POST)
    if not answers:
        return JsonResponse({'ok': False}, status=400)
    attempt.answers = dict(attempt.answers, **answers)
    attempt.save(update_fields=['answers'])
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
    sections = [{'name': name, 'right': attempt.by_section[key][0], 'total': attempt.by_section[key][1]}
                for key, name in SECTIONS if key in attempt.by_section]
    return render(request, 'ort/result.html', {
        'title': _('Результат'), 'attempt': attempt, 'rows': rows, 'only_wrong': only_wrong, 'sections': sections,
        'approximate': logic.approximate_score(attempt), 'letters': LETTERS[attempt.language],
        'topic_name': SECTION_NAMES.get(attempt.section), 'questions_total': OrtQuestion.objects.count(),
    })
