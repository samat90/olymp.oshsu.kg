"""Section "Тесты": the teacher's tests (questions, settings, results, checking, live mode, export) and the
student's side (entering by code or link, taking a test, the result, appeals)."""
import json
import operator
import secrets
from datetime import datetime, timedelta
from functools import reduce, wraps
from io import BytesIO

from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, IntegerField, Max, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.http import Http404, HttpResponse, HttpResponsePermanentRedirect, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils import translation
from django.utils.translation import gettext as _, gettext_lazy as _l
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt, ensure_csrf_cookie
from django.views.decorators.http import require_POST

from judge.models import (AICheckAllowance, AICheckUsage, Exam, ExamAnswer, ExamAppeal, ExamAttempt,
                          ExamBlock, ExamDecision, ExamEvent, ExamTemplate, GameSession, GroupMember, Notification,
                          Profile, Quiz, QuizQuestion)
from judge.models.exam import CODE_LENGTH, is_exam_code, new_exam_code, new_exam_key
from judge.models.interface import MiscConfig
from judge.utils import course_logic, exam_ai, exams, feedback, form_answers, person_name, roles
from judge.utils.event_detail import event_detail
from judge.utils.excel import safe_cell
from judge.utils.exams import ExamError
from judge.utils.notifications import notify
from judge.views.quiz_editor import copy_question, new_key, renumber

GUEST_COOKIE = 'ex_guest'
GUEST_SALT = 'exam-guest'
MAX_EXAMS = 300
MAX_TEMPLATES = 30
PAGE = 30
EVENT_KINDS = {ExamEvent.HIDDEN, ExamEvent.BLUR, ExamEvent.FULLSCREEN, ExamEvent.COPY, ExamEvent.PASTE,
               ExamEvent.PRINTSCREEN, ExamEvent.CONTEXT}
TABS = ('responses', 'question', 'individual', 'summary', 'questions', 'students', 'review', 'events', 'appeals',
        'similar')


def message(request, text, status=400, back=None):
    return render(request, 'exam/message.html', {'title': _('Формы'), 'message': text,
                                                 'back': back or reverse('exam_home')}, status=status)


def json_error(text, status=400):
    return JsonResponse({'error': str(text)}, status=status)


def read_json(request):
    try:
        body = json.loads(request.body or b'{}')
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def teacher_only(view):
    """Teachers with the right «Тесты» and site admins."""
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not Exam.may_create(request.user):
            return message(request, _('Создавать формы могут преподаватели с доступом от администратора.'),
                           status=403)
        return view(request, *args, **kwargs)
    return wrapper


def own_exam(request, key, check=False):
    exam = Exam.objects.select_related('pool', 'group', 'author__user').filter(key=key, is_deleted=False).first()
    if exam is None or not (exam.can_check(request.user) if check else exam.can_edit(request.user)):
        raise Http404()
    return exam


def exam_view(view):
    """The author's (or an admin's) page of one test: `exam` instead of the key."""
    @wraps(view)
    @login_required
    def wrapper(request, key, *args, **kwargs):
        exam = own_exam(request, key)
        return view(request, exam, *args, **kwargs)
    return wrapper


def check_view(view):
    """A page of checking: the author, an admin or an assistant of the test."""
    @wraps(view)
    @login_required
    def wrapper(request, key, *args, **kwargs):
        exam = own_exam(request, key, check=True)
        return view(request, exam, *args, **kwargs)
    return wrapper


def safe_next(request, default):
    target = request.POST.get('next') or ''
    if target.startswith('?'):   # only a tab of the default page
        target = default.split('?')[0] + target
    if target and url_has_allowed_host_and_scheme(target, {request.get_host()}, require_https=request.is_secure()):
        return target
    return default


def back_to(request, exam, tab=None):
    default = reverse('exam_answers', args=[exam.key]) + ('?tab=%s' % tab if tab else '')
    return redirect(safe_next(request, default))


@csrf_exempt
def legacy_redirect(request, rest, prefix):
    """/tests/... and /t/... (the section's addresses before it became «Формы»): the same page at the new address.
    A form sent to an old address keeps its method and body (307); the new address checks it as usual."""
    target = prefix + rest
    if request.META.get('QUERY_STRING'):
        target += '?' + request.META['QUERY_STRING']
    if request.method in ('GET', 'HEAD'):
        return HttpResponsePermanentRedirect(target)
    response = HttpResponse(status=307)
    response['Location'] = target
    return response


# ---------------------------------------------------------------- home: the teacher's tests, the student's works

# The band «Создать» on the page of forms (as in Google Forms): kind, mode, icon, name; one press makes it.
STARTS = (
    ('form', '', 'fa-plus', _l('Пустая форма')),
    ('control', '', 'fa-check-square-o', _l('Тест')),
    ('survey', '', 'fa-bar-chart', _l('Опрос')),
    ('control', Exam.LIVE, 'fa-bolt', _l('Вживую на занятии')),
)
START_KINDS = ('form', 'control', 'survey')
MORE_ICONS = {'practice': 'fa-repeat', 'homework': 'fa-home', 'entrance': 'fa-sign-in', 'final': 'fa-flag-checkered',
              'adaptive': 'fa-line-chart', 'material': 'fa-book'}
LIST_SORTS = {'': ('-updated', '-id'), 'new': ('-created', '-id'), 'title': ('title', 'id')}


def home(request):
    context = {'title': _('Формы'), 'kinds': exams.KINDS, 'code': ''}
    user = request.user
    if user.is_authenticated:
        context['can_create'] = Exam.may_create(user)
        context['is_teacher'] = user.profile.is_teacher
        if context['can_create']:
            rows = Exam.objects.filter(author=request.profile, is_deleted=False).select_related('group') \
                .annotate(done=Count('attempts', filter=Q(attempts__status__in=ExamAttempt.DONE)),
                          active=Count('attempts', filter=Q(attempts__status=ExamAttempt.ACTIVE))) \
                .order_by('-updated', '-id')
            sort = request.GET.get('sort', '')
            sort = sort if sort in LIST_SORTS else ''
            rows = rows.order_by(*LIST_SORTS[sort])
            query = request.GET.get('q', '').strip()[:100]
            if query:
                rows = rows.filter(title__icontains=query)
            groups = exams.teacher_groups(request.profile)
            group = groups.filter(id=request.GET.get('group')).first() if request.GET.get('group', '').isdigit() \
                else None
            if group is not None:
                rows = rows.filter(group=group)
            status = request.GET.get('status', '')
            status = status if status in exams.LIST_STATUSES else ''
            if status:
                rows = exams.filter_by_status(rows, status)
            context.update({'query': query, 'group_id': group.id if group else None, 'status': status, 'sort': sort,
                            'groups': groups, 'templates': ExamTemplate.objects.filter(author=request.profile),
                            'starts': STARTS, 'kind_names': exams.KIND_NAMES, 'more_icons': MORE_ICONS,
                            'more': [(code, name) for code, name in exams.KINDS if code not in START_KINDS]})
            context['page'] = Paginator(rows, PAGE).get_page(request.GET.get('page'))
            context['review'] = dict(ExamAnswer.objects.filter(
                attempt__exam__author=request.profile, attempt__exam__is_deleted=False, needs_review=True,
                attempt__status__in=ExamAttempt.DONE).values('attempt__exam_id').annotate(c=Count('id'))
                .values_list('attempt__exam_id', 'c'))
        # «Мои результаты»: the forms of others; the teacher's own answers to their forms are in «Ответы».
        context['works'] = [w for w in my_works(request.profile) if w.exam.author_id != request.profile.id]
        context['assisting'] = Exam.objects.filter(is_deleted=False, settings__assistants__contains=[user.username]) \
            .exclude(author=request.profile).select_related('author__user').order_by('-updated')[:30]
        context['is_admin'] = Exam.is_admin(user)
    return render(request, 'exam/home.html', context)


def my_works(profile):
    """The student's tests: the last attempt of each, newest first."""
    rows = ExamAttempt.objects.filter(profile=profile, exam__is_deleted=False, exam__is_hidden=False) \
        .select_related('exam').order_by('-started')[:200]
    seen, works = set(), []
    for attempt in rows:
        if attempt.exam_id in seen:
            continue
        seen.add(attempt.exam_id)
        attempt.shown = exams.result_visible(attempt)
        works.append(attempt)
    return works[:50]


def enter(request):
    """A code typed on the page of the tests (or the quiz join page): a test, else a game with this PIN."""
    code = ''.join(ch for ch in (request.GET.get('code') or '').upper() if ch.isalnum())[:CODE_LENGTH]
    if is_exam_code(code) and Exam.objects.filter(code=code, is_deleted=False).exists():
        return redirect('exam_start', code=code)
    if code.isdigit() and len(code) == CODE_LENGTH and \
            GameSession.objects.filter(pin=code).exclude(status=GameSession.FINISHED).exists():
        return redirect(reverse('quiz_join') + '?pin=' + code)
    return render(request, 'exam/home.html', {
        'title': _('Формы'), 'code': code, 'code_error': _('Форма с таким кодом не найдена') if code else '',
        'works': my_works(request.profile) if request.user.is_authenticated else [],
        # The page that says the code was not found: the box of the code in front, for teachers too.
        'can_create': False,
        'kinds': exams.KINDS}, status=404 if code else 200)


@teacher_only
@require_POST
def create(request):
    if not request.user.is_superuser and \
            Exam.objects.filter(author=request.profile, is_deleted=False).count() >= MAX_EXAMS:
        return message(request, _('Можно создать не более %d форм.') % MAX_EXAMS)
    kind = request.POST.get('kind') if request.POST.get('kind') in exams.KIND_NAMES else exams.DEFAULT_KIND
    title = ' '.join(request.POST.get('title', '').split())[:160] or untitled(kind)
    mode = Exam.LIVE if request.POST.get('mode') == Exam.LIVE else Exam.SELF
    group = exams.teacher_groups(request.profile).filter(id=request.POST.get('group') or 0).first()
    with transaction.atomic():
        pool = Quiz.objects.create(author=request.profile, title=title[:120], key=new_key(), purpose=Quiz.EXAM,
                                   access=Quiz.LINK)
        template = ExamTemplate.objects.filter(author=request.profile, id=request.POST.get('template') or 0).first()
        if template is not None:
            kind = template.kind if template.kind in exams.KIND_NAMES else kind
            mode = template.mode
            cfg = exams.clean_settings(template.settings, kind, base=exams.preset(kind))
            if request.POST.get('title', '').strip() == '':
                title = untitled(kind)
        else:
            cfg = exams.preset(kind)
        if group is not None:
            cfg['access'] = 'group'
            cfg['guests'] = False
        # As in Google Forms a form takes answers at once; a test opens when the teacher opens it.
        exam = Exam.objects.create(author=request.profile, title=title, key=new_exam_key(), code=new_exam_code(),
                                   pool=pool, group=group, kind=kind, mode=mode, settings=cfg,
                                   is_open=kind in exams.PLAIN_KINDS and mode == Exam.SELF)
    return redirect(reverse('exam_questions', args=[exam.key]) + '?new=1')


def untitled(kind):
    """The name of a form just made, until it is named in the editor (Google's «Новая форма»)."""
    return str(_('Новая форма') if kind in exams.PLAIN_KINDS else _('Новый тест'))


# ---------------------------------------------------------------- the teacher's pages of one test

def dashboard_context(request, exam, tab):
    cfg = exams.settings_of(exam)
    return {
        'exam': exam, 'cfg': cfg, 'tab': tab, 'kind_name': exams.KIND_NAMES.get(exam.kind, exam.kind),
        'link': request.build_absolute_uri(reverse('exam_start', args=[exam.code])),
        'questions_count': exam.pool.questions.exclude(type=QuizQuestion.SECTION).count(),
        'blocks': exam.blocks.exists(),
        'counts': exams.overview(exam), 'is_assistant': not exam.can_edit(request.user),
    }


@exam_view
def dashboard(request, exam):
    exams.close_overdue(exam)
    exam_ai.resume_waiting(exam)
    context = dashboard_context(request, exam, 'overview')
    context['title'] = exam.title
    context['recent'] = exam.attempts.select_related('profile__user').order_by('-started')[:8]
    context['length'] = len(exams.build_variant(exam, 'preview', context['cfg'])) if context['questions_count'] or \
        context['blocks'] else 0
    context['journal'] = exam.group_id and exam_in_journal(exam)
    return render(request, 'exam/dashboard.html', context)


def exam_in_journal(exam):
    from judge.models import HomeworkItem
    return HomeworkItem.objects.filter(exam=exam, homework__is_deleted=False).select_related('homework').first()


# The builder of a form (resources/exam/builder.js): the main types first, as in Google Forms, then the others.
MAIN_TYPES = (QuizQuestion.TEXT, QuizQuestion.OPEN, QuizQuestion.SINGLE, QuizQuestion.MULTI, QuizQuestion.DROPDOWN,
              QuizQuestion.SCALE, QuizQuestion.GRID, QuizQuestion.DATE, QuizQuestion.TIME, QuizQuestion.FILE)
SHORT_NAMES = {QuizQuestion.TEXT: _l('Текст (строка)'), QuizQuestion.OPEN: _l('Текст (абзац)'),
               QuizQuestion.SINGLE: _l('Один из списка'), QuizQuestion.MULTI: _l('Несколько из списка')}
# The icons of the list of types in the builder, close to Google Forms' (the quiz editor keeps its own).
BUILDER_ICONS = {QuizQuestion.TEXT: 'fa-minus', QuizQuestion.OPEN: 'fa-align-left',
                 QuizQuestion.DROPDOWN: 'fa-chevron-circle-down', QuizQuestion.FILE: 'fa-cloud-upload',
                 QuizQuestion.SCALE: 'fa-ellipsis-h', QuizQuestion.GRID: 'fa-th'}


def builder_config(quiz, exam=None):
    from judge.views.quiz_editor import LANGUAGES, TYPE_INFO, graded_of, question_dict, question_limit, questions_of
    graded = graded_of(quiz)
    names = dict(QuizQuestion.TYPES)
    order = list(MAIN_TYPES) + [t for t, _name in QuizQuestion.TYPES if t not in MAIN_TYPES]
    types = [{'code': t, 'name': str(SHORT_NAMES.get(t, names[t])), 'icon': BUILDER_ICONS.get(t, TYPE_INFO[t][0]),
              'main': t in MAIN_TYPES, 'scored': t not in QuizQuestion.EXAM_UNSCORED} for t in order]
    config = {
        'quiz': {'key': quiz.key}, 'questions': [question_dict(q, graded) for q in questions_of(quiz)],
        'types': types, 'graded': graded, 'bank': exam is None, 'languages': LANGUAGES,
        'difficulties': [(code, str(name)) for code, name in QuizQuestion.DIFFICULTIES],
        'topics': sorted(set(quiz.questions.exclude(topic='').values_list('topic', flat=True)))[:200],
        'maxQuestions': question_limit(quiz),
        'urls': {'api': reverse('quiz_api_data', args=[quiz.key]), 'template': reverse('quiz_import_template'),
                 'bank': reverse('exam_bank')},
    }
    if exam is not None:
        config['exam'] = {'key': exam.key, 'title': exam.title, 'description': exam.description, 'kind': exam.kind}
        config['urls'].update({'meta': reverse('exam_meta', args=[exam.key]),
                               'preview': reverse('exam_preview', args=[exam.key])})
    return config


@exam_view
@ensure_csrf_cookie
def questions(request, exam):
    context = dashboard_context(request, exam, 'questions')
    context.update({'title': _('Вопросы: %s') % exam.title, 'quiz': exam.pool,
                    'config': builder_config(exam.pool, exam), 'has_attempts': exam.attempts.exists()})
    return render(request, 'exam/questions.html', context)


@exam_view
@require_POST
def meta_api(request, exam):
    """{title, description, graded} of the form, from the head of the builder."""
    body = read_json(request)
    fields = []
    if 'title' in body:
        title = ' '.join(str(body.get('title') or '').split())[:160]
        if not title:
            return json_error(_('Укажите название формы'))
        exam.title = title
        fields.append('title')
    if 'description' in body:
        exam.description = str(body.get('description') or '').replace('\r\n', '\n').strip()[:3000]
        fields.append('description')
    if 'graded' in body:
        exam.settings = dict(exam.settings or {}, graded=bool(body.get('graded')))
        fields.append('settings')
    if fields:
        exam.save(update_fields=fields + ['updated'])
    return JsonResponse({'title': exam.title, 'description': exam.description,
                         'graded': exams.settings_of(exam)['graded']})


def parse_time(value):
    value = (value or '').strip()
    if not value:
        return None
    try:
        moment = datetime.strptime(value, '%Y-%m-%dT%H:%M')
    except ValueError:
        return None
    return timezone.make_aware(moment, timezone.get_current_timezone())


@exam_view
def settings_page(request, exam):
    error = ''
    if request.method == 'POST':
        error = save_settings(request, exam)
        if not error:
            return redirect(reverse('exam_settings', args=[exam.key]) + '?saved=1')
    context = dashboard_context(request, exam, 'settings')
    block_rows = exams.block_counts(exam)
    context.update({
        'title': _('Настройки: %s') % exam.title, 'error': error, 'saved': request.GET.get('saved'),
        'groups': exams.teacher_groups(exam.author), 'kinds': exams.KINDS,
        'block_rows': block_rows, 'difficulties': QuizQuestion.DIFFICULTIES,
        'variant_count': exams.variant_count(block_rows), 'many_variants': exams.MANY_VARIANTS,
        'same_blocks': exams.same_for_all(block_rows),
        'baselines': Exam.objects.filter(author_id=exam.author_id, is_deleted=False).exclude(id=exam.id)
        .order_by('-updated').values_list('key', 'title')[:100],
        'templates': ExamTemplate.objects.filter(author=request.profile), 'template_saved': request.GET.get('template'),
        'topics': sorted(set(exam.pool.questions.exclude(topic='').values_list('topic', flat=True)) |
                         set(bank_topics(exam.author))),
        'ai_left': exam_ai.remaining(exam.author), 'ai_limit': exam_ai.daily_limit(exam.author),
        'opens': timezone.localtime(exam.opens_at).strftime('%Y-%m-%dT%H:%M') if exam.opens_at else '',
        'closes': timezone.localtime(exam.closes_at).strftime('%Y-%m-%dT%H:%M') if exam.closes_at else '',
    })
    return render(request, 'exam/settings.html', context)


@exam_view
@require_POST
def template_save(request, exam):
    title = ' '.join(request.POST.get('title', '').split())[:80]
    if not title:
        return redirect(reverse('exam_settings', args=[exam.key]) + '#templates')
    templates = ExamTemplate.objects.filter(author=request.profile)
    template = templates.filter(title=title).first()
    if template is None and templates.count() >= MAX_TEMPLATES:
        return message(request, _('Можно сохранить не более %d шаблонов.') % MAX_TEMPLATES,
                       back=reverse('exam_settings', args=[exam.key]))
    template = template or ExamTemplate(author=request.profile, title=title)
    template.kind, template.mode, template.settings = exam.kind, exam.mode, exams.settings_of(exam)
    template.save()
    return redirect(reverse('exam_settings', args=[exam.key]) + '?template=1#templates')


@teacher_only
@require_POST
def template_delete(request, template_id):
    ExamTemplate.objects.filter(author=request.profile, id=template_id).delete()
    return redirect(safe_next(request, reverse('exam_home')))


@exam_view
def print_page(request, exam):
    cfg = exams.settings_of(exam)
    count = cfg.get('variants') or 1
    one = request.GET.get('v', '')
    numbers = [int(one)] if one.isdigit() and 1 <= int(one) <= count else list(range(1, count + 1))
    variants = exams.print_variants(exam, cfg, numbers)
    return render(request, 'exam/print.html', {
        'exam': exam, 'cfg': cfg, 'variants': variants, 'with_key': request.GET.get('key') == '1',
        'title': _('Печать: %s') % exam.title,
    })


@exam_view
def growth_page(request, exam):
    context = dashboard_context(request, exam, 'answers')
    report = exams.growth(exam, context['cfg'])
    if report is None:
        return redirect(reverse('exam_settings', args=[exam.key]) + '#f-baseline')
    context.update({'title': _('Рост: %s') % exam.title, 'report': report})
    return render(request, 'exam/growth.html', context)


def bank_topics(profile):
    bank = exams.bank_of(profile, create=False)
    if bank is None:
        return []
    return bank.questions.exclude(topic='').values_list('topic', flat=True).distinct()[:200]


def save_settings(request, exam):
    post = request.POST
    title = ' '.join(post.get('title', '').split())[:160]
    if not title:
        return _('Укажите название формы')
    kind = post.get('kind') if post.get('kind') in exams.KIND_NAMES else exam.kind
    raw = {key: post.get(key) for key in exams.BASE if key in post}
    for flag in exams.FLAGS:
        raw[flag] = post.get(flag) == 'on'
    raw['thresholds'] = {'5': post.get('t5'), '4': post.get('t4'), '3': post.get('t3')}
    raw['allowed'] = post.get('allowed', '')
    names = exams.clean_usernames(post.get('assistants', ''))
    if len(names) > exams.MAX_ASSISTANTS:
        return _('Помощников не больше %(n)s') % {'n': exams.MAX_ASSISTANTS}
    found = {u.lower(): u for u in User.objects.filter(
        reduce(operator.or_, (Q(username__iexact=n) for n in names), Q(pk__in=[]))).values_list('username', flat=True)}
    missing = [n for n in names if n.lower() not in found]
    if missing:
        return _('Нет пользователя: %s') % ', '.join(missing[:3])
    raw['assistants'] = [found[n.lower()] for n in names if found[n.lower()] != exam.author.user.username]
    raw['baseline'] = post.get('baseline', '') if Exam.objects.filter(
        author_id=exam.author_id, key=post.get('baseline', ''), is_deleted=False).exclude(id=exam.id).exists() else ''
    if kind != exam.kind and post.get('apply_preset') == 'on':
        cfg = exams.preset(kind)
        cfg['assistants'] = raw['assistants']
    else:
        cfg = exams.clean_settings(raw, kind, base=exams.settings_of(exam))
    opens, closes = parse_time(post.get('opens_at')), parse_time(post.get('closes_at'))
    if opens and closes and closes <= opens:
        return _('Время закрытия должно быть позже открытия')
    group = exams.teacher_groups(exam.author).filter(id=post.get('group') or 0).first()
    if cfg['access'] == 'group' and group is None:
        return _('Чтобы ограничить доступ классом, выберите класс')
    mode = Exam.LIVE if post.get('mode') == Exam.LIVE else Exam.SELF
    if mode != exam.mode and exam.attempts.filter(status=ExamAttempt.ACTIVE).exists():
        return _('Режим нельзя изменить, пока форму заполняют')
    exam.title = title
    exam.description = post.get('description', '').replace('\r\n', '\n').strip()[:3000]
    exam.kind, exam.mode, exam.group, exam.settings = kind, mode, group, cfg
    exam.opens_at, exam.closes_at = opens, closes
    exam.reminded = False
    exam.done_notified = False
    with transaction.atomic():
        exam.save()
        Quiz.objects.filter(id=exam.pool_id).update(title=title[:120])
        save_blocks(exam, post)
    return ''


def save_blocks(exam, post):
    """Rows of the blocks table: source, topic, difficulty, count, points (empty rows are dropped)."""
    sources = post.getlist('block_source')
    topics = post.getlist('block_topic')
    levels = post.getlist('block_difficulty')
    counts = post.getlist('block_count')
    points = post.getlist('block_points')
    rows = []
    for n, source in enumerate(sources[:20]):
        try:
            count = int(counts[n])
        except (IndexError, ValueError):
            continue
        if count <= 0:
            continue
        try:
            value = float(points[n].replace(',', '.')) if n < len(points) and points[n].strip() else None
        except ValueError:
            value = None
        if value is not None and not 0 <= value <= 100:
            value = None
        level = levels[n] if n < len(levels) and levels[n] in dict(QuizQuestion.DIFFICULTIES) else ''
        rows.append(ExamBlock(exam=exam, order=n, source=ExamBlock.BANK if source == 'bank' else ExamBlock.POOL,
                              topic=' '.join((topics[n] if n < len(topics) else '').split())[:60],
                              difficulty=level, count=min(count, 100), points=value))
    exam.blocks.all().delete()
    ExamBlock.objects.bulk_create(rows)


@exam_view
@require_POST
def toggle(request, exam):
    action = request.POST.get('action')
    if action == 'open':
        if not exam.pool.questions.exists() and not exam.blocks.exists():
            return message(request, _('Сначала добавьте вопросы.'),
                           back=reverse('exam_questions', args=[exam.key]))
        first = not exam.is_open and not exam.attempts.exists()
        exam.is_open = True
        exam.save(update_fields=['is_open', 'updated'])
        cfg = exams.settings_of(exam)
        if first and exam.group_id and cfg['notify_open']:
            members = GroupMember.objects.filter(group_id=exam.group_id, is_removed=False) \
                .values_list('profile_id', flat=True)
            notify(list(members), Notification.EXAM, {'what': 'open', 'test': exam.title},
                   url=reverse('exam_start', args=[exam.code]))
        if cfg['journal'] == 'auto' and exam.group_id:
            exams.push_to_journal(exam, request.profile)
    elif action == 'close':
        exam.is_open = False
        exam.save(update_fields=['is_open', 'updated'])
    return redirect(safe_next(request, reverse('exam_dashboard', args=[exam.key])))


@exam_view
@require_POST
def delete(request, exam):
    Exam.objects.filter(id=exam.id).update(is_deleted=True, is_open=False)
    Quiz.objects.filter(id=exam.pool_id).update(is_deleted=True)
    feedback.deleted(request)
    return redirect('exam_home')


@exam_view
@require_POST
def duplicate(request, exam):
    if not request.user.is_superuser and \
            Exam.objects.filter(author=request.profile, is_deleted=False).count() >= MAX_EXAMS:
        return message(request, _('Можно создать не более %d форм.') % MAX_EXAMS)
    with transaction.atomic():
        title = (_('Копия: %s') % exam.title)[:160]
        pool = Quiz.objects.create(author=request.profile, title=title[:120], key=new_key(), purpose=Quiz.EXAM,
                                   access=Quiz.LINK)
        for question in exam.pool.questions.order_by('order', 'id').prefetch_related('options'):
            copy_question(question, pool, question.order)
        copy = Exam.objects.create(author=request.profile, title=title, description=exam.description,
                                   key=new_exam_key(), code=new_exam_code(), pool=pool, group=exam.group,
                                   kind=exam.kind, mode=exam.mode, settings=exam.settings)
        ExamBlock.objects.bulk_create([ExamBlock(exam=copy, order=b.order, source=b.source, topic=b.topic,
                                                 difficulty=b.difficulty, count=b.count, points=b.points)
                                       for b in exam.blocks.all()])
    feedback.saved(request, _('Копия создана'))
    return redirect('exam_dashboard', key=copy.key)


@exam_view
@require_POST
def journal(request, exam):
    try:
        homework = exams.push_to_journal(exam, request.profile)
    except ExamError as e:
        return message(request, str(e), back=reverse('exam_settings', args=[exam.key]))
    return redirect('class_homework', group_id=homework.group_id, homework_id=homework.id)


# ---------------------------------------------------------------- results

@check_view
def answers(request, exam):
    exams.close_overdue(exam)
    exam_ai.resume_waiting(exam)
    context = dashboard_context(request, exam, 'answers')
    cfg = context['cfg']
    tab = request.GET.get('tab') if request.GET.get('tab') in TABS else 'responses'
    context.update({'title': _('Ответы: %s') % exam.title, 'sub': tab,
                    'anonymous': bool(cfg.get('anonymous'))})
    attempts = exam.attempts.select_related('profile__user').order_by('-started')
    if tab in ('responses', 'question', 'individual'):
        done = form_answers.done_attempts(exam)
        context['done_count'] = len(done)
        if tab == 'responses':
            context['summary'] = form_answers.form_summary(exam, done)
            context['insights'] = form_answers.insights(done, cfg['graded'])
        elif tab == 'question':
            context.update(question_view(request, exam, done))
        else:
            context.update(individual_view(request, done))
        return render(request, 'exam/answers.html', context)
    context['done_count'] = exam.attempts.filter(status__in=ExamAttempt.DONE).count()
    if tab == 'summary':
        counted = exams.counted_attempts(exam, cfg)
        done = list(counted.values())
        context['counted'] = sorted(done, key=lambda a: a.name.lower())
        context['active'] = attempts.filter(status=ExamAttempt.ACTIVE)
        percents = [a.percent for a in done if a.status != ExamAttempt.ANNULLED]
        context['average'] = round(sum(percents) / len(percents), 1) if percents else None
        grades = {}
        for attempt in done:
            if attempt.grade:
                grades[attempt.grade] = grades.get(attempt.grade, 0) + 1
        context['grades'] = sorted(grades.items(), key=lambda kv: kv[0], reverse=True) \
            if cfg['scale'] == 'five' else []
        context['histogram'] = histogram(percents)
    elif tab == 'questions':
        done = exam.attempts.filter(status__in=ExamAttempt.DONE)
        context['stats'] = exams.question_stats(exam, done)
    elif tab == 'students':
        context['page'] = Paginator(attempts, 50).get_page(request.GET.get('page'))
    elif tab == 'review':
        queue = list(exams.review_queue(exam)[:100])
        for answer in queue:
            answer.entry = answer.attempt.variant[answer.index]
        context['queue'] = queue
        context['ai_failed'] = ExamAnswer.objects.filter(attempt__exam=exam, needs_review=True,
                                                         ai_status__in=('error', 'limit', 'wait')).count()
        context['ai_left'] = exam_ai.remaining(exam.author)
    elif tab == 'events':
        context['flagged'] = attempts.filter(Q(events__gt=0) | Q(answers__is_fast=True)).distinct()[:300]
    elif tab == 'appeals':
        rows = list(ExamAppeal.objects.filter(answer__attempt__exam=exam).select_related(
            'answer__attempt__profile__user').order_by('status', '-created')[:200])
        for appeal in rows:
            appeal.entry = appeal.answer.attempt.variant[appeal.answer.index]
            appeal.value_text = exams.value_text(appeal.entry, appeal.answer.value)
        context['appeals'] = rows
    elif tab == 'similar':
        rows = list(exam.similar_pairs.select_related('first__attempt__profile__user',
                                                      'second__attempt__profile__user')[:500])
        context['groups'] = similar_groups(rows)
    return render(request, 'exam/answers.html', context)


def int_param(request, name, default):
    try:
        return int(request.GET.get(name, default))
    except (TypeError, ValueError):
        return default


def question_view(request, exam, done):
    """«Вопрос»: one question chosen from the list, every answer to it."""
    choices = form_answers.question_list(form_answers.form_entries(exam, done))
    if not choices:
        return {'choices': []}
    ids = [entry['qid'] for number, entry in choices]
    qid = int_param(request, 'q', ids[0])
    place = ids.index(qid) if qid in ids else 0
    number, entry = choices[place]
    return {'choices': [(n, e['qid'], form_answers.title_of(e)) for n, e in choices], 'place': place,
            'current': {'number': number, 'qid': entry['qid'], 'type': entry['type'],
                        'text': form_answers.title_of(entry)},
            'prev_q': ids[place - 1] if place else None, 'next_q': ids[place + 1] if place + 1 < len(ids) else None,
            'found': form_answers.question_answers(done, entry['qid'])}


def individual_view(request, done):
    """«Отдельные ответы»: one response at a time, the first handed in is number 1."""
    if not done:
        return {'response': None}
    n = min(max(int_param(request, 'n', 1), 1), len(done))
    attempt = done[n - 1]
    return {'response': attempt, 'n': n, 'rows': form_answers.response_rows(attempt),
            'jumps': [(i, a) for i, a in enumerate(done, start=1)]}


def similar_groups(pairs):
    """Joins pairs of similar answers into groups, so five equal answers show as one group, not ten pairs."""
    parent = {}

    def root(answer_id):
        while parent.setdefault(answer_id, answer_id) != answer_id:
            parent[answer_id] = parent[parent[answer_id]]
            answer_id = parent[answer_id]
        return answer_id

    answers, best = {}, {}
    for pair in pairs:
        answers[pair.first_id], answers[pair.second_id] = pair.first, pair.second
        parent[root(pair.first_id)] = root(pair.second_id)
    for pair in pairs:
        key = root(pair.first_id)
        best[key] = max(best.get(key, 0), pair.score)
    groups = {}
    for answer_id, answer in answers.items():
        groups.setdefault(root(answer_id), []).append(answer)
    result = []
    for key, members in groups.items():
        members.sort(key=lambda answer: answer.attempt.name)
        texts = []
        for answer in members:
            for text in texts:
                if text['value'] == answer.value:
                    text['answers'].append(answer)
                    break
            else:
                texts.append({'value': answer.value, 'answers': [answer]})
        result.append({'score': best[key], 'index': members[0].index, 'answers': members, 'texts': texts})
    result.sort(key=lambda group: (group['index'], -group['score']))
    return result


def histogram(percents):
    bins = [0] * 10
    for value in percents:
        bins[min(int(value // 10), 9)] += 1
    top = max(bins) or 1
    return [{'label': '%d–%d' % (n * 10, n * 10 + 10), 'count': c, 'height': round(100 * c / top)}
            for n, c in enumerate(bins)]


def own_attempt(exam, attempt_id):
    return get_object_or_404(ExamAttempt.objects.select_related('profile__user'), id=attempt_id, exam=exam)


def answer_rows(attempt, by_index):
    """The questions of a work with the answers, numbered as the student saw them (sections are not counted)."""
    rows = []
    for entry in exams.public_entries(attempt.variant):
        index = entry['i']
        full = attempt.variant[index]
        answer = by_index.get(index)
        rows.append({'index': index, 'number': entry.get('num'), 'entry': full, 'answer': answer,
                     'value': exams.value_text(full, answer.value) if answer else ''})
    return rows


@check_view
def attempt_page(request, exam, attempt_id):
    attempt = own_attempt(exam, attempt_id)
    if exams.overdue(attempt):
        attempt = exams.submit(attempt, by_timer=True)
    by_index = {a.index: a for a in attempt.answers.select_related('graded_by__user').prefetch_related('appeals')}
    rows = answer_rows(attempt, by_index)
    context = dashboard_context(request, exam, 'answers')
    context.update({
        'title': '%s: %s' % (exam.title, attempt.name), 'attempt': attempt, 'rows': rows,
        'events': attempt.event_log.all()[:500], 'decisions': attempt.decisions.select_related('teacher__user'),
        'actions': ExamDecision.ACTIONS, 'event_names': dict(ExamEvent.KINDS),
        'others': exam.attempts.filter(profile=attempt.profile, guest_token=attempt.guest_token)
        .exclude(id=attempt.id).order_by('started') if attempt.profile_id or attempt.guest_token else [],
    })
    return render(request, 'exam/attempt.html', context)


@check_view
@require_POST
def grade(request, exam, answer_id):
    answer = get_object_or_404(ExamAnswer.objects.select_related('attempt'), id=answer_id, attempt__exam=exam)
    if answer.attempt.status in (ExamAttempt.ACTIVE, ExamAttempt.ANNULLED):
        return message(request, _('Эту работу сейчас нельзя оценить.'))
    points = request.POST.get('points')
    if points in (None, '') and request.POST.get('use_ai') and answer.ai_points is not None:
        points = answer.ai_points
    try:
        exams.grade_answer(answer, request.profile, points, request.POST.get('comment', ''))
    except ExamError as e:
        if request.headers.get('x-requested-with') == 'fetch':
            return json_error(e)
        return message(request, str(e))
    if request.headers.get('x-requested-with') == 'fetch':
        attempt = ExamAttempt.objects.get(id=answer.attempt_id)
        return JsonResponse({'ok': True, 'score': attempt.score, 'grade': attempt.grade, 'status': attempt.status})
    feedback.saved(request)
    return back_to(request, exam, 'review')


@check_view
@require_POST
def accept_ai(request, exam):
    """All AI suggestions of the review queue (or of one question) become the points."""
    queue = ExamAnswer.objects.filter(attempt__exam=exam, needs_review=True, ai_points__isnull=False,
                                      ai_status='done').exclude(attempt__status=ExamAttempt.ANNULLED)
    if request.POST.get('question'):
        queue = queue.filter(question_key=request.POST.get('question'))
    for answer in queue.select_related('attempt')[:500]:
        exams.grade_answer(answer, request.profile, answer.ai_points, answer.teacher_comment)
    feedback.saved(request)
    return back_to(request, exam, 'review')


@exam_view
@require_POST
def ai_recheck(request, exam):
    cfg = exams.settings_of(exam)
    if cfg['ai_check'] == 'off':
        return message(request, _('Проверка ИИ выключена в настройках формы.'),
                       back=reverse('exam_settings', args=[exam.key]))
    ids = list(ExamAnswer.objects.filter(attempt__exam=exam, needs_review=True,
                                         ai_status__in=('error', 'limit', 'wait', 'queued'))
               .values_list('id', flat=True)[:500])
    exam_ai.recheck(exam, ids)
    return back_to(request, exam, 'review')


@exam_view
@require_POST
def decide(request, exam, attempt_id):
    attempt = own_attempt(exam, attempt_id)
    try:
        exams.decide(attempt, request.profile, request.POST.get('action'), request.POST.get('points'),
                     request.POST.get('reason'))
    except ExamError as e:
        return message(request, str(e), back=reverse('exam_attempt', args=[exam.key, attempt.id]))
    feedback.saved(request)
    return redirect('exam_attempt', key=exam.key, attempt_id=attempt.id)


@exam_view
@require_POST
def finish_attempt(request, exam, attempt_id):
    """The teacher hands in a student's work (a student who left the room, a frozen phone)."""
    attempt = own_attempt(exam, attempt_id)
    exams.submit(attempt)
    feedback.saved(request, _('Работа сдана'))
    return redirect(safe_next(request, reverse('exam_attempt', args=[exam.key, attempt.id])))


@exam_view
@require_POST
def reply_appeal(request, exam, appeal_id):
    appeal = get_object_or_404(ExamAppeal.objects.select_related('answer__attempt'), id=appeal_id,
                               answer__attempt__exam=exam)
    try:
        exams.reply_appeal(appeal, request.profile, request.POST.get('decision') == 'accept',
                           request.POST.get('reply'), request.POST.get('points'))
    except ExamError as e:
        return message(request, str(e), back=reverse('exam_answers', args=[exam.key]) + '?tab=appeals')
    feedback.saved(request)
    return back_to(request, exam, 'appeals')


@check_view
def export(request, exam):
    """Excel: the answer table first (one row for each response), then for a graded form the results, every
    answer in detail and the recorded events."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    exams.close_overdue(exam)
    cfg = exams.settings_of(exam)
    book = Workbook()
    main = book.active
    main.title = _('Ответы')[:31]
    done = form_answers.done_attempts(exam)
    form_answers.answers_sheet(main, exam, done, cfg['graded'], file_url=lambda answer: request.build_absolute_uri(
        reverse('exam_answer_file', args=[exam.code, answer.id])))
    bold = Font(bold=True)
    sheets = []
    if cfg['graded']:
        attempts = list(exam.attempts.select_related('profile__user').prefetch_related('answers')
                        .order_by('started'))
        sheets += [results_sheet(book, exam, cfg, attempts, bold), details_sheet(book, attempts, bold)]
    if cfg['graded'] or ExamEvent.objects.filter(attempt__exam=exam).exists():
        sheets.append(events_sheet(book, exam, bold))
    for ws in sheets:
        for column in ws.columns:
            width = max(len(str(c.value or '')) for c in column[:200])
            ws.column_dimensions[column[0].column_letter].width = min(max(width + 2, 8), 60)
        ws.freeze_panes = 'A2'
    book.active = 0
    buf = BytesIO()
    book.save(buf)
    response = HttpResponse(buf.getvalue(),
                            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename="form-%s.xlsx"' % exam.code
    return response


def results_sheet(book, exam, cfg, attempts, bold):
    sheet = book.create_sheet(_('Итоги')[:31])
    counted = {a.id for a in exams.counted_attempts(exam, cfg).values()}
    sheet.append([_('Ученик'), _('Логин'), _('Группа'), _('Попытка'), _('Засчитана'), _('Статус'), _('Начало'),
                  _('Сдано'), _('Баллы'), _('Из'), '%', _('Оценка'), _('Снято баллов'), _('Нарушений')])
    for cell in sheet[1]:
        cell.font = bold
    status_names = dict(ExamAttempt.STATUSES)
    class_title = exam.group.title if exam.group_id else ''
    for attempt in attempts:
        sheet.append([safe_cell(attempt.name), safe_cell(attempt.profile.user.username if attempt.profile_id else ''),
                      safe_cell(attempt.guest_group or (class_title if attempt.profile_id else '')), attempt.number,
                      _('да') if attempt.id in counted else '',
                      str(status_names.get(attempt.status, attempt.status)), local(attempt.started),
                      local(attempt.submitted), attempt.score, attempt.max_score, attempt.percent, attempt.grade,
                      attempt.penalty, attempt.events])
    return sheet


def details_sheet(book, attempts, bold):
    sheet = book.create_sheet(_('Подробно')[:31])
    sheet.append([_('Ученик'), _('Попытка'), _('Вопрос'), _('Текст вопроса'), _('Ответ'), _('Верный ответ'),
                  _('Баллы'), _('Из'), _('Баллы ИИ'), _('Комментарий'), _('Время, с')])
    for cell in sheet[1]:
        cell.font = bold
    for attempt in attempts:
        by_index = {a.index: a for a in attempt.answers.all()}
        for index, entry in enumerate(attempt.variant):
            if not exams.answerable(entry):
                continue
            answer = by_index.get(index)
            sheet.append([safe_cell(attempt.name), attempt.number, index + 1,
                          safe_cell((entry.get('source_text') or '')[:500]),
                          safe_cell(exams.value_text(entry, answer.value) if answer else ''),
                          safe_cell(entry.get('correct') or ''), answer.points if answer else 0, entry['points'],
                          answer.ai_points if answer else None,
                          safe_cell((answer.teacher_comment or answer.ai_comment) if answer else ''),
                          round(answer.time_ms / 1000, 1) if answer else None])
    return sheet


def events_sheet(book, exam, bold):
    sheet = book.create_sheet(_('Нарушения')[:31])
    sheet.append([_('Ученик'), _('Попытка'), _('Время'), _('Событие'), _('Подробности'), _('Засчитано')])
    for cell in sheet[1]:
        cell.font = bold
    names = dict(ExamEvent.KINDS)
    for event in ExamEvent.objects.filter(attempt__exam=exam).select_related('attempt__profile__user') \
            .order_by('attempt_id', 'time')[:20000]:
        sheet.append([safe_cell(event.attempt.name), event.attempt.number, local(event.time),
                      str(names.get(event.kind, event.kind)), safe_cell(event_detail(event.detail)),
                      _('да') if event.counted else _('повтор')])
    return sheet


def local(moment):
    return timezone.localtime(moment).strftime('%d.%m.%Y %H:%M:%S') if moment else ''


# ---------------------------------------------------------------- live mode (the teacher's screen)

@exam_view
@ensure_csrf_cookie
def live(request, exam):
    context = dashboard_context(request, exam, 'live')
    context.update({'title': _('Вживую: %s') % exam.title, 'live': exams.live_state(exam),
                    'qr': reverse('exam_qr', args=[exam.code]),
                    'join_url': request.build_absolute_uri(reverse('exam_start', args=[exam.code])).split('://', 1)[-1],
                    'state_url': reverse('exam_live_state', args=[exam.key]),
                    'action_url': reverse('exam_live_action', args=[exam.key])})
    return render(request, 'exam/live.html', context)


def live_payload(exam):
    state = exams.live_state(exam)
    attempts = exam.attempts.exclude(status=ExamAttempt.ANNULLED)
    joined = attempts.count()
    index = state.get('index', 0)
    total = exams.live_length(exam)
    data = {'status': state['status'], 'index': index, 'total': total, 'joined': joined,
            'writing': attempts.filter(status=ExamAttempt.ACTIVE).count(),
            'answered': exams.live_answered(exam, index) if state['status'] == 'question' else 0,
            'opened': state.get('opened'), 'left': exams.shown_left(exams.live_question_left(exam))}
    sample = attempts.order_by('started').first()
    if sample is not None and state['status'] == 'question' and index < len(sample.variant):
        entry = sample.variant[index]
        type_name = str(dict(QuizQuestion.TYPES).get(entry['type'], entry['type']))
        data['question'] = {'text': entry['text'], 'type': type_name, 'points': entry['points']}
        if exams.settings_of(exam)['show_chart']:
            data['chart'] = exams.live_chart(exam, index, entry)
    return data


@exam_view
def live_state(request, exam):
    return JsonResponse(live_payload(exam))


@exam_view
@require_POST
def live_action(request, exam):
    action = read_json(request).get('action') or request.POST.get('action')
    if action not in ('start', 'next', 'prev', 'finish', 'reset'):
        return json_error(_('Неизвестное действие'))
    if exam.mode != Exam.LIVE:
        return json_error(_('Форма не в живом режиме'))
    if action == 'start' and not exam.pool.questions.exists() and not exam.blocks.exists():
        return json_error(_('В форме нет вопросов.'))
    if action == 'reset' and exam.attempts.exists():
        return json_error(_('Форму уже заполняли. Сделайте копию, чтобы изменить её.'))
    exams.live_action(exam, action)
    return JsonResponse(live_payload(Exam.objects.get(id=exam.id)))


# ---------------------------------------------------------------- the question bank

@teacher_only
def bank(request):
    bank = exams.bank_of(request.profile)
    rows = bank.questions.order_by('order', 'id').prefetch_related('options')
    query = request.GET.get('q', '').strip()[:100]
    topic = request.GET.get('topic', '').strip()[:60]
    level = request.GET.get('difficulty', '')
    kind = request.GET.get('type', '')
    if query:
        rows = rows.filter(text__icontains=query)
    if topic:
        rows = rows.filter(topic__iexact=topic)
    if level in dict(QuizQuestion.DIFFICULTIES):
        rows = rows.filter(difficulty=level)
    if kind in dict(QuizQuestion.TYPES):
        rows = rows.filter(type=kind)
    topics = bank.questions.exclude(topic='').values('topic').annotate(c=Count('id')).order_by('topic')
    page = Paginator(rows, 50).get_page(request.GET.get('page'))
    stats = exams.bank_stats(question.id for question in page)
    return render(request, 'exam/bank.html', {
        'title': _('Банк вопросов'), 'bank': bank, 'page': page,
        'query': query, 'topic': topic, 'level': level, 'kind': kind, 'topics': topics, 'stats': stats,
        'total': bank.questions.count(), 'types': QuizQuestion.TYPES, 'difficulties': QuizQuestion.DIFFICULTIES,
        'my_exams': Exam.objects.filter(author=request.profile, is_deleted=False).select_related('pool')
        .order_by('-updated')[:100],
        'my_quizzes': Quiz.objects.filter(author=request.profile, is_deleted=False, purpose=Quiz.QUIZ)
        .annotate(n=Count('questions')).filter(n__gt=0).order_by('-updated')[:100],
        'done': request.GET.get('done'),
    })


@teacher_only
@ensure_csrf_cookie
def bank_edit(request):
    bank = exams.bank_of(request.profile)
    return render(request, 'exam/bank_edit.html', {'title': _('Банк вопросов: редактор'), 'quiz': bank,
                                                   'config': builder_config(bank)})


def copy_into(questions, target, topic=''):
    """Copies questions to the end of a test or the bank; returns how many."""
    from judge.views.quiz_editor import question_limit
    room = question_limit(target) - target.questions.count()
    order = (target.questions.aggregate(m=Max('order'))['m'] or 0) + 1
    added = 0
    with transaction.atomic():
        for question in questions[:max(room, 0)]:
            if question.type in QuizQuestion.EXAM_ONLY and target.purpose == Quiz.QUIZ:
                continue
            copy = copy_question(question, target, order)
            if topic and not copy.topic:
                QuizQuestion.objects.filter(id=copy.id).update(topic=topic[:60])
            order += 1
            added += 1
        renumber(target)
    Quiz.objects.filter(id=target.id).update(updated=timezone.now())
    return added


@teacher_only
@require_POST
def bank_import(request):
    """Questions of one of my quizzes or tests go to the bank."""
    bank = exams.bank_of(request.profile)
    source = Quiz.objects.filter(key=request.POST.get('quiz'), author=request.profile, is_deleted=False) \
        .exclude(purpose=Quiz.BANK).first()
    if source is None:
        raise Http404()
    topic = ' '.join(request.POST.get('topic', '').split())[:60]
    added = copy_into(list(source.questions.order_by('order', 'id').prefetch_related('options')), bank, topic)
    return redirect(reverse('exam_bank') + '?done=%d' % added)


@teacher_only
@require_POST
def bank_to_exam(request):
    """Chosen bank questions are copied into a test."""
    bank = exams.bank_of(request.profile)
    exam = Exam.objects.filter(key=request.POST.get('exam'), is_deleted=False).first()
    if exam is None or not exam.can_edit(request.user):
        raise Http404()
    ids = [int(i) for i in request.POST.getlist('q') if i.isdigit()]
    chosen = list(bank.questions.filter(id__in=ids).order_by('order', 'id').prefetch_related('options'))
    if not chosen:
        return message(request, _('Выберите вопросы.'), back=reverse('exam_bank'))
    copy_into(chosen, exam.pool)
    feedback.saved(request, _('Добавлено вопросов: %d') % len(chosen))
    return redirect('exam_questions', key=exam.key)


@exam_view
@require_POST
def exam_to_bank(request, exam):
    """All questions of a test are saved to the bank (to build variants from them later)."""
    bank = exams.bank_of(exam.author)
    added = copy_into(list(exam.pool.questions.order_by('order', 'id').prefetch_related('options')), bank)
    return redirect(reverse('exam_bank') + '?done=%d' % added)


@teacher_only
@require_POST
def bank_delete(request):
    bank = exams.bank_of(request.profile)
    ids = [int(i) for i in request.POST.getlist('q') if i.isdigit()]
    bank.questions.filter(id__in=ids).delete()
    renumber(bank)
    feedback.deleted(request)
    return redirect(safe_next(request, reverse('exam_bank')))


# ---------------------------------------------------------------- the site admin's page

def admin_only(view):
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not Exam.is_admin(request.user):
            raise Http404()
        return view(request, *args, **kwargs)
    return wrapper


@admin_only
def admin_page(request):
    if request.method == 'POST':
        action = request.POST.get('action')
        if action in ('limit', 'allowance') and not roles.is_developer(request.user):
            raise PermissionDenied()
        if action == 'limit':
            try:
                limit = max(int(request.POST.get('limit', '')), 0)
            except ValueError:
                limit = exam_ai.DEFAULT_LIMIT
            MiscConfig.objects.filter(key='test_ai_check_limit').delete()
            MiscConfig.objects.create(key='test_ai_check_limit', value=str(limit))
        elif action in ('hide', 'unhide'):
            Exam.objects.filter(id=request.POST.get('exam') or 0).update(is_hidden=action == 'hide')
        elif action == 'allowance':
            profile_id = request.POST.get('profile') or 0
            value = request.POST.get('daily_limit', '').strip()
            if request.POST.get('unlimited') == 'on':
                AICheckAllowance.objects.update_or_create(profile_id=profile_id, defaults={'daily_limit': None})
            elif value.isdigit():
                AICheckAllowance.objects.update_or_create(profile_id=profile_id,
                                                          defaults={'daily_limit': min(int(value), 100000)})
            else:   # empty: back to the common limit
                AICheckAllowance.objects.filter(profile_id=profile_id).delete()
        feedback.saved(request)
        return redirect(safe_next(request, reverse('exam_admin')))
    rows, filters = admin_rows(request.GET)
    page = Paginator(rows, 50).get_page(request.GET.get('page'))
    authors = list(Profile.objects.filter(exams__isnull=False).select_related('user').annotate(
        forms=Count('exams', distinct=True),
        responses=Count('exams__attempts', filter=Q(exams__attempts__status__in=ExamAttempt.DONE), distinct=True))
        .order_by('-forms', '-responses', 'user__username'))
    done = ExamAttempt.objects.filter(status__in=ExamAttempt.DONE)
    stats = {'forms': Exam.objects.count(), 'authors': len(authors), 'responses': done.count(),
             'week': done.filter(submitted__gte=timezone.now() - timedelta(days=7)).count()}
    today = timezone.localdate()
    usage = AICheckUsage.objects.filter(day=today).select_related('profile__user').order_by('-count')[:50]
    for row in usage:
        row.limit = exam_ai.daily_limit(row.profile)
    params = request.GET.copy()
    params.pop('page', None)
    params.pop('author', None)
    return render(request, 'exam/admin.html', {
        'title': _('Формы: администрирование'), 'page': page, 'stats': stats, 'filters': filters,
        'authors': authors, 'top_authors': authors[:20],
        'author_options': sorted(authors, key=lambda p: person_label(p).lower()),
        'kinds': exams.KINDS, 'kind_names': exams.KIND_NAMES, 'sorts': ADMIN_SORTS,
        'other_params': params.urlencode(),
        'limit': exam_ai.daily_limit_default(), 'usage': usage,
        'allowances': AICheckAllowance.objects.select_related('profile__user').order_by('profile__user__username'),
        'teachers': teachers_with_right(),
        'is_developer': roles.is_developer(request.user),
    })


ADMIN_SORTS = {'updated': ('-updated', '-id'), 'created': ('-created', '-id'),
               'responses': ('-done', '-updated', '-id'), 'title': ('title', 'id')}
ADMIN_STATUSES = exams.LIST_STATUSES + ('hidden', 'deleted')


def person_label(profile):
    return profile.user.get_full_name() or profile.user.username


def admin_rows(params):
    """Every form of the site with its counts, filtered and sorted by the GET parameters of the admin page."""
    questions = QuizQuestion.objects.filter(quiz=OuterRef('pool')).order_by().values('quiz') \
        .annotate(c=Count('id')).values('c')
    rows = Exam.objects.select_related('author__user', 'pool').annotate(
        done=Count('attempts', filter=Q(attempts__status__in=ExamAttempt.DONE), distinct=True),
        active=Count('attempts', filter=Q(attempts__status=ExamAttempt.ACTIVE), distinct=True),
        questions=Coalesce(Subquery(questions, output_field=IntegerField()), 0))
    query = params.get('q', '').strip()[:100]
    for word in query.split()[:5]:
        rows = rows.filter(Q(title__icontains=word) | Q(code__icontains=word) |
                           Q(author__user__username__icontains=word) | Q(author__user__first_name__icontains=word) |
                           Q(author__user__last_name__icontains=word))
    author = params.get('author', '')
    author = int(author) if author.isdigit() else None
    if author:
        rows = rows.filter(author_id=author)
    kind = params.get('kind', '')
    kind = kind if kind in exams.KIND_NAMES else ''
    if kind:
        rows = rows.filter(kind=kind)
    status = params.get('status', '')
    status = status if status in ADMIN_STATUSES else ''
    if status == 'hidden':
        rows = rows.filter(is_hidden=True)
    elif status == 'deleted':
        rows = rows.filter(is_deleted=True)
    elif status:
        rows = exams.filter_by_status(rows, status)
    sort = params.get('sort', '')
    sort = sort if sort in ADMIN_SORTS else 'updated'
    return rows.order_by(*ADMIN_SORTS[sort]), {'q': query, 'author': author, 'kind': kind, 'status': status,
                                               'sort': sort}


def teachers_with_right():
    rows = Profile.objects.filter(is_teacher=True).select_related('user').order_by('user__username')
    return [p for p in rows[:500] if p.has_teacher_right('tests')]


# ---------------------------------------------------------------- the student's side

def guest_token(request):
    raw = request.COOKIES.get(GUEST_COOKIE)
    if raw:
        try:
            return signing.loads(raw, salt=GUEST_SALT)
        except signing.BadSignature:
            pass
    return ''


def set_guest_cookie(response, token):
    response.set_cookie(GUEST_COOKIE, signing.dumps(token, salt=GUEST_SALT), max_age=30 * 86400, httponly=True,
                        samesite='Lax')


def open_exam(code):
    code = (code or '').upper()
    if not is_exam_code(code):
        raise Http404()
    exam = Exam.objects.select_related('pool', 'author__user', 'group').filter(code=code, is_deleted=False).first()
    if exam is None or exam.is_hidden:
        raise Http404()
    return exam


def owner_of(request):
    """(profile, guest token) of the person at the page."""
    if request.user.is_authenticated:
        return request.profile, ''
    return None, guest_token(request)


def password_ok(request, exam):
    return exam.id in request.session.get('exam_pw', [])


def in_test_language(view):
    """The student's pages of a test in the language the teacher chose for it (if any)."""
    @wraps(view)
    def wrapper(request, code, *args, **kwargs):
        exam = open_exam(code)
        language = exams.settings_of(exam)['language']
        if not language:
            return view(request, code, *args, **kwargs)
        with translation.override(language):
            response = view(request, code, *args, **kwargs)
            if hasattr(response, 'render') and not getattr(response, 'is_rendered', True):
                response.render()
            return response
    return wrapper


def needs_name(user, cfg):
    """A test that asks for the surname and the name in the profile before it starts."""
    return cfg['require_name'] and user.is_authenticated and not (user.first_name.strip() and user.last_name.strip())


@ensure_csrf_cookie
@in_test_language
def start_page(request, code):
    exam = open_exam(code)
    cfg = exams.settings_of(exam)
    profile, token = owner_of(request)
    current = exams.active_attempt(exam, profile, token) if (profile or token) else None
    if current is not None:
        return redirect('exam_take', code=exam.code)
    problem = exams.entry_problem(exam, request.user, cfg, token, password_ok(request, exam))
    previous = list(exams.attempts_of(exam, profile, token).exclude(status=ExamAttempt.ACTIVE)
                    .order_by('-started')) if (profile or token) else []
    for attempt in previous:
        attempt.shown = exams.result_visible(attempt, cfg)
    left = exams.attempts_left(exam, cfg, profile, token) if (profile or token) else cfg['attempts'] or None
    length = exams.live_length(exam) if exam.mode == Exam.LIVE else \
        (sum(b.count for b in exam.blocks.all()) or exam.pool.questions.exclude(type=QuizQuestion.SECTION).count())
    error = request.GET.get('error', '')[:200]
    # As in Google Forms the link opens the form itself: when there is nothing to fill in before it, the page sends
    # its button by script (a GET never starts an attempt, so link previews and robots start nothing).
    auto = exam.is_plain and exam.mode == Exam.SELF and not problem and not error and \
        (request.user.is_authenticated or cfg['anonymous']) and not needs_name(request.user, cfg) and \
        (left is None or left > 0) and (not previous or request.GET.get('again') == '1')
    return render(request, 'exam/start.html', {
        'title': exam.title, 'exam': exam, 'cfg': cfg, 'kind_name': exams.KIND_NAMES.get(exam.kind, ''),
        'problem': problem, 'previous': previous, 'left': left,
        'length': length, 'error': error, 'is_author': exam.can_edit(request.user), 'auto': auto,
        'live': exams.live_state(exam), 'needs_name': needs_name(request.user, cfg),
    })


@require_POST
@in_test_language
def go(request, code):
    exam = open_exam(code)
    cfg = exams.settings_of(exam)
    profile, token = owner_of(request)
    back = reverse('exam_start', args=[exam.code])
    if cfg['password'] and not password_ok(request, exam) and not exam.can_edit(request.user):
        if request.POST.get('password', '') != cfg['password']:
            return redirect(back + '?error=' + _('Неверный пароль'))
        request.session['exam_pw'] = (request.session.get('exam_pw', []) + [exam.id])[-50:]
    problem = exams.entry_problem(exam, request.user, cfg, token, True)
    if problem:
        return redirect(back + '?error=' + problem)
    new_guest = False
    name = group = ''
    if needs_name(request.user, cfg) and exams.active_attempt(exam, profile, token) is None:
        last = ' '.join(request.POST.get('last_name', '').split())[:150]
        first = ' '.join(request.POST.get('first_name', '').split())[:150]
        if not last or not first:
            return redirect(back + '?error=' + _('Укажите фамилию и имя'))
        user = request.user
        user.last_name, user.first_name = last, first
        user.save(update_fields=['last_name', 'first_name'])
    if profile is None:
        name = ' '.join(request.POST.get('name', '').split())[:120]
        group = ' '.join(request.POST.get('group', '').split())[:60]
        if cfg['anonymous']:
            name = group = ''
        elif len(name) < 3:
            return redirect(back + '?error=' + _('Укажите фамилию и имя'))
        name = person_name.normalize(name)
        if not token:
            token = secrets.token_urlsafe(18)
            new_guest = True
    if exams.active_attempt(exam, profile, token) is None:
        left = exams.attempts_left(exam, cfg, profile, token)
        if left is not None and left <= 0:
            return redirect(back + '?error=' + _('Попытки закончились'))
        try:
            exams.start(exam, request, profile=profile, guest_name=name, guest_group=group, token=token)
        except ExamError as e:
            return redirect(back + '?error=' + str(e))
    response = redirect('exam_take', code=exam.code)
    if new_guest:
        set_guest_cookie(response, token)
    return response


def my_attempt(request, exam):
    profile, token = owner_of(request)
    if profile is None and not token:
        return None
    return exams.active_attempt(exam, profile, token)


@never_cache
@ensure_csrf_cookie
@in_test_language
def take(request, code):
    exam = open_exam(code)
    attempt = my_attempt(request, exam)
    if attempt is None:
        return redirect('exam_start', code=exam.code)
    exams.check_presence(attempt, request)
    cfg = exams.settings_of(exam)
    live = exam.mode == Exam.LIVE
    if cfg['question_seconds'] and not live:
        exams.open_question(attempt, attempt.position)
    saved_answers = list(attempt.answers.all())
    saved = {a.index: a.value for a in saved_answers}
    total = len(attempt.variant)
    shown_total = (attempt.plan or {}).get('total') or total if cfg['adaptive'] and not live else total
    feedback = {}
    if cfg['instant_feedback'] and not live:
        for answer in saved_answers:
            if 0 <= answer.index < total:
                item = exams.feedback_of(answer, attempt.variant[answer.index])
                if item:
                    feedback[str(answer.index)] = item
    config = take_config(exam, cfg, attempt.variant, shown_total)
    config.update({
        'feedback': feedback,
        'material': exams.material_of(cfg), 'materialRead': 'm' in (attempt.timing or {}),
        'answers': {str(k): exams.match_to_page(attempt.variant[k], v) for k, v in saved.items()
                    if 0 <= k < total},
        'position': attempt.position,
        'left': max(int((attempt.deadline - timezone.now()).total_seconds()), 0) if attempt.deadline else None,
        'questionLeft': exams.shown_left(exams.live_question_left(exam, cfg) if live else
                                         exams.question_left(attempt, attempt.position, cfg)),
        'watermark': watermark_text(request, attempt),
        'events': attempt.events,
        'live': exam.mode == Exam.LIVE, 'liveState': exams.live_state(exam),
    })
    return render(request, 'exam/take.html', {'title': exam.title, 'exam': exam, 'config': config,
                                              'attempt': attempt, 'cfg': cfg})


TAKE_SETTINGS = ('one_per_page', 'navigation', 'progress', 'required_all', 'fullscreen', 'watermark', 'no_copy',
                 'track_leave', 'printscreen', 'protection', 'show_violations', 'theme', 'blur', 'question_seconds',
                 'instant_feedback', 'adaptive')


def take_config(exam, cfg, variant, shown_total):
    """What the page of a form gets in common for the student and the teacher's preview."""
    questions = exams.public_entries(variant, shown_total)
    numbered = sum(1 for entry in variant if exams.answerable(entry))
    return {
        'code': exam.code, 'title': exam.title, 'description': exams.html(exam.description), 'plain': exam.is_plain,
        'questions': questions,
        'total': shown_total - (len(variant) - numbered),
        'settings': {k: cfg[k] for k in TAKE_SETTINGS},
        'urls': {'answer': reverse('exam_answer', args=[exam.code]), 'event': reverse('exam_event', args=[exam.code]),
                 'submit': reverse('exam_submit', args=[exam.code]), 'state': reverse('exam_state', args=[exam.code]),
                 'start': reverse('exam_start', args=[exam.code]), 'upload': reverse('exam_upload', args=[exam.code])},
    }


@exam_view
@never_cache
def preview(request, exam):
    """The form as a student sees it, filled in by the teacher for a look: nothing is saved."""
    cfg = dict(exams.settings_of(exam), protection='off', fullscreen=False, watermark=False, track_leave=False,
               printscreen=False, no_copy=False, blur=False, question_seconds=0, instant_feedback=False,
               adaptive=False)
    variant = exams.build_variant(exam, secrets.token_hex(4), cfg)
    config = take_config(exam, cfg, variant, len(variant))
    config.update({'preview': True, 'feedback': {}, 'material': exams.material_of(cfg), 'materialRead': False,
                   'answers': {}, 'position': 0, 'left': None, 'questionLeft': None, 'watermark': '', 'events': 0,
                   'live': False, 'liveState': {}, 'back': reverse('exam_questions', args=[exam.key])})
    return render(request, 'exam/take.html', {'title': exam.title, 'exam': exam, 'config': config, 'cfg': cfg,
                                              'preview': True})


def watermark_text(request, attempt):
    who = course_logic.student_name(request.user) if request.user.is_authenticated else attempt.guest_name
    return '%s · %s' % (who, timezone.localtime().strftime('%d.%m %H:%M'))


@require_POST
@in_test_language
def answer_api(request, code):
    exam = open_exam(code)
    attempt = my_attempt(request, exam)
    if attempt is None:
        return json_error(_('Работа уже сдана или время вышло.'), 409)
    body = read_json(request)
    try:
        index = int(body.get('index'))
    except (TypeError, ValueError):
        return json_error(_('Нет такого вопроса.'))
    try:
        answer = exams.save_answer(attempt, index, body.get('value'), body.get('time_ms'), body.get('signals'))
    except ExamError as e:
        return json_error(e, 409 if attempt.status != ExamAttempt.ACTIVE else 400)
    data = {'ok': True, 'index': answer.index}
    if getattr(answer, 'feedback', None):
        data['feedback'] = answer.feedback
    if getattr(answer, 'next_entry', None):
        data['next'] = answer.next_entry
    return JsonResponse(data)


@require_POST
@in_test_language
def upload_api(request, code):
    """multipart: index, file → the answer to a question «Файл»."""
    from judge.utils import form_files
    exam = open_exam(code)
    attempt = my_attempt(request, exam)
    if attempt is None:
        return json_error(_('Работа уже сдана или время вышло.'), 409)
    try:
        index = int(request.POST.get('index'))
        entry = attempt.variant[index]
    except (TypeError, ValueError, IndexError):
        return json_error(_('Нет такого вопроса.'))
    if entry.get('type') != QuizQuestion.FILE or index < 0:
        return json_error(_('Нет такого вопроса.'))
    try:
        value = form_files.store(exam.id, request.FILES.get('file'), entry.get('file') or {})
    except form_files.FileError as e:
        return json_error(e)
    try:
        answer = exams.save_answer(attempt, index, value, request.POST.get('time_ms'), uploaded=True)
    except ExamError as e:
        form_files.remove(value)
        return json_error(e, 409 if attempt.status != ExamAttempt.ACTIVE else 400)
    return JsonResponse({'ok': True, 'index': answer.index, 'value': {'name': value['name'], 'size': value['size']}})


def answer_file(request, code, answer_id):
    """The file of an answer: to the person who sent it and to whoever checks the form."""
    from django.http import FileResponse
    from judge.utils import form_files
    exam = Exam.objects.filter(code=code).first()
    if exam is None:
        raise Http404()
    answer = get_object_or_404(ExamAnswer.objects.select_related('attempt'), id=answer_id, attempt__exam=exam)
    profile, token = owner_of(request)
    attempt = answer.attempt
    mine = (profile is not None and attempt.profile_id == profile.id) or \
        (profile is None and token and attempt.guest_token == token)
    if not (mine or exam.can_check(request.user)):
        raise Http404()
    path = form_files.path_of(answer.value)
    if path is None:
        raise Http404()
    response = FileResponse(open(path, 'rb'), as_attachment=True, filename=answer.value.get('name') or 'file',
                            content_type='application/octet-stream')
    response['X-Content-Type-Options'] = 'nosniff'
    response['Cache-Control'] = 'private, no-store'
    return response


@require_POST
def event_api(request, code):
    exam = open_exam(code)
    attempt = my_attempt(request, exam)
    if attempt is None:
        return JsonResponse({'ok': False})
    body = read_json(request)
    kind = body.get('kind')
    if kind == 'read':
        exams.mark_read(attempt)
        return JsonResponse({'ok': True})
    if kind not in EVENT_KINDS:
        return json_error(_('Неизвестное событие'))
    exams.record_event(attempt, kind, str(body.get('detail') or '')[:200], exams.ip_of(request))
    row = ExamAttempt.objects.filter(id=attempt.id).values('events', 'status').first()
    reply = {'ok': True, 'events': row['events']}
    limit = exams.settings_of(exam)['leave_limit']
    if limit and kind in exams.LEAVES:
        reply['leaves'], reply['limit'] = exams.leaves_of(attempt), limit
        reply['active'] = row['status'] == ExamAttempt.ACTIVE
    return JsonResponse(reply)


@require_POST
@in_test_language
def submit_api(request, code):
    exam = open_exam(code)
    attempt = my_attempt(request, exam)
    if attempt is None:
        return JsonResponse({'ok': True, 'url': reverse('exam_start', args=[exam.code])})
    cfg = exams.settings_of(exam)
    if cfg['required_all'] or any(e.get('required') for e in attempt.variant):
        answered = set(attempt.answers.exclude(value=None).values_list('index', flat=True))
        numbers = {e['i']: e.get('num') for e in exams.public_entries(attempt.variant)}
        missing = [numbers[i] or i + 1 for i, e in enumerate(attempt.variant)
                   if (cfg['required_all'] or e.get('required')) and i not in answered and e['type'] != 'poll' and
                   exams.answerable(e)]
        if missing and not read_json(request).get('timer'):
            return json_error(_('Ответьте на обязательные вопросы: %s') % ', '.join(map(str, missing[:20])))
    attempt = exams.submit(attempt)
    return JsonResponse({'ok': True, 'url': reverse('exam_result', args=[exam.code, attempt.id])})


@never_cache
def state_api(request, code):
    exam = open_exam(code)
    attempt = my_attempt(request, exam)
    data = {'active': attempt is not None, 'live': exams.live_state(exam)}
    if attempt is not None:
        data['left'] = max(int((attempt.deadline - timezone.now()).total_seconds()), 0) if attempt.deadline else None
        data['question_left'] = exams.shown_left(exams.live_question_left(exam))
        data['events'] = attempt.events
    else:
        last = exams.attempts_of(exam, *owner_of(request)).order_by('-started').first() \
            if any(owner_of(request)) else None
        data['url'] = reverse('exam_result', args=[exam.code, last.id]) if last else \
            reverse('exam_start', args=[exam.code])
    return JsonResponse(data)


@in_test_language
def result(request, code, attempt_id):
    exam = open_exam(code)
    profile, token = owner_of(request)
    attempt = get_object_or_404(ExamAttempt, id=attempt_id, exam=exam)
    mine = (profile is not None and attempt.profile_id == profile.id) or \
        (profile is None and token and attempt.guest_token == token)
    if not mine:
        if exam.can_edit(request.user):
            return redirect('exam_attempt', key=exam.key, attempt_id=attempt.id)
        raise Http404()
    if attempt.status == ExamAttempt.ACTIVE:
        return redirect('exam_take', code=exam.code)
    cfg = exams.settings_of(exam)
    shown = exams.result_visible(attempt, cfg)
    rows = []
    if shown in ('answers', 'full'):
        rows = answer_rows(attempt, {a.index: a for a in attempt.answers.prefetch_related('appeals')})
    left = exams.attempts_left(exam, cfg, profile, token)
    return render(request, 'exam/result.html', {
        'title': exam.title, 'exam': exam, 'attempt': attempt, 'cfg': cfg, 'shown': shown, 'rows': rows,
        'appeal_open': exams.appeal_open(attempt, cfg), 'retry': exam.accepting() and (left is None or left > 0),
        'violations': attempt.events if cfg['show_violations'] else None, 'is_author': exam.can_edit(request.user),
    })


@login_required
@require_POST
def appeal(request, code, answer_id):
    exam = open_exam(code)
    answer = get_object_or_404(ExamAnswer.objects.select_related('attempt'), id=answer_id, attempt__exam=exam,
                               attempt__profile=request.profile)
    try:
        exams.create_appeal(answer, request.POST.get('text'))
    except ExamError as e:
        return message(request, str(e), back=reverse('exam_result', args=[exam.code, answer.attempt_id]))
    return redirect(reverse('exam_result', args=[exam.code, answer.attempt_id]) + '#q%d' % (answer.index + 1))


def qr_code(request, code):
    import qrcode
    import qrcode.image.svg
    exam = open_exam(code)
    url = request.build_absolute_uri(reverse('exam_start', args=[exam.code]))
    image = qrcode.make(url, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=1)
    buf = BytesIO()
    image.save(buf)
    response = HttpResponse(buf.getvalue(), content_type='image/svg+xml')
    response['Cache-Control'] = 'public, max-age=3600'
    return response
