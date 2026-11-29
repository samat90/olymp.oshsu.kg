"""The ORT question bank on the site: the list with filters, editing questions, reading texts and sections,
and import from Excel or CSV. For administrators and teachers; sections for administrators only."""
import re
from urllib.parse import parse_qsl, urlencode

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from judge.models import MiscConfig, OrtPassage, OrtQuestion, OrtSection
from judge.models.ort import ORT_LANGUAGES
from judge.utils import ort as logic, ort_bank, ort_import
from judge.utils.ort_bank import BankError, MAX_OPTIONS

PAGE_SIZE = 30
BULK_MAX = 500
FILTERS = ('q', 'section', 'language', 'topic', 'status', 'checked', 'mine', 'passage')


def bank_page(view):
    """Signed-in teachers and administrators; for everybody else the pages do not exist."""
    @login_required
    def wrapped(request, *args, **kwargs):
        if not ort_bank.can_manage(request.user):
            raise Http404()
        return view(request, *args, **kwargs)
    wrapped.__name__ = view.__name__
    return wrapped


def as_id(value):
    return int(value) if value.isdecimal() and len(value) < 10 else 0


def chosen_filters(params):
    return {name: params.get(name, '').replace('\x00', '')[:100] for name in FILTERS if params.get(name)}


def page_of(request, params):
    """The next questions older than `before`, and the address of the page after them."""
    rows = ort_bank.filtered(params, request.profile)
    before = as_id(request.GET.get('before', ''))
    total = None if before else rows.count()
    if before:
        rows = rows.filter(id__lt=before)
    found = list(rows[:PAGE_SIZE + 1])
    next_url = None
    if len(found) > PAGE_SIZE:
        found = found[:PAGE_SIZE]
        next_url = '%s?%s' % (reverse('ort_bank'), urlencode(dict(params, before=found[-1].id, partial=1)))
    names = logic.section_names()
    for row in found:
        row.section_name = names.get(row.section, row.section)
        row.mine_to_delete = ort_bank.can_delete(request.user, row)
    return found, next_url, total


@bank_page
def home(request):
    params = chosen_filters(request.GET)
    rows, next_url, total = page_of(request, params)
    context = {'rows': rows, 'next_url': next_url, 'letters': ort_import.LETTERS}
    if request.GET.get('partial'):
        return render(request, 'ort/bank_rows.html', context)
    topics = OrtQuestion.objects.filter(is_deleted=False).exclude(topic='')
    for name in ('section', 'language'):
        if params.get(name):
            topics = topics.filter(**{name: params[name]})
    alive = OrtQuestion.objects.filter(is_deleted=False)
    context.update({
        'title': _('Банк вопросов ОРТ'), 'params': params, 'total': total,
        'sections': list(OrtSection.objects.filter(is_deleted=False)), 'languages': ORT_LANGUAGES,
        'topics': list(topics.order_by('topic').values_list('topic', flat=True).distinct()[:300]),
        'counts': alive.aggregate(all=Count('id'), checked=Count('id', filter=Q(verified_at__isnull=False)),
                                  hidden=Count('id', filter=Q(is_active=False))),
        'is_admin': ort_bank.is_admin(request.user), 'query': urlencode(params),
        'done': as_id(request.GET.get('done', '')), 'skipped': as_id(request.GET.get('skipped', '')),
        'acted': 'done' in request.GET,
    })
    return render(request, 'ort/bank.html', context)


@bank_page
@require_POST
def bulk(request):
    action = request.POST.get('action')
    ids = [as_id(value) for value in request.POST.getlist('id')[:BULK_MAX]]
    changed, skipped = 0, 0
    if action in ort_bank.ACTIONS and ids:
        changed, skipped = ort_bank.apply_action(action, [i for i in ids if i], request.user)
    # Back to the same filters; the query is rebuilt, so it cannot lead anywhere else.
    params = chosen_filters(dict(parse_qsl(request.POST.get('query', '')[:1000])))
    params.update(done=changed, skipped=skipped)
    return redirect('%s?%s' % (reverse('ort_bank'), urlencode(params)))


def form_values(question):
    """What the question form shows."""
    if question is None:
        return {'section': '', 'language': 'ru', 'topic': '', 'text': '', 'explanation': '', 'passage': 0,
                'options': [''] * MAX_OPTIONS, 'correct': 0, 'active': True, 'checked': False}
    return {'section': question.section, 'language': question.language, 'topic': question.topic,
            'text': question.text, 'explanation': question.explanation, 'passage': question.passage_id or 0,
            'options': (list(question.options) + [''] * MAX_OPTIONS)[:MAX_OPTIONS], 'correct': question.correct,
            'active': question.is_active, 'checked': question.verified_at is not None}


def posted_values(post):
    return {'section': post.get('section', ''), 'language': post.get('language', ''),
            'topic': post.get('topic', ''), 'text': post.get('text', ''),
            'explanation': post.get('explanation', ''), 'passage': as_id(post.get('passage', '')),
            'options': [post.get('option%d' % n, '') for n in range(MAX_OPTIONS)],
            'correct': as_id(post['correct']) if post.get('correct', '').isdecimal() else None,
            'active': bool(post.get('active')), 'checked': bool(post.get('checked'))}


@bank_page
def question(request, question_id=None):
    row = None
    if question_id is not None:
        row = get_object_or_404(OrtQuestion.objects.select_related('verified_by__user', 'edited_by__user'),
                                id=question_id, is_deleted=False)
    error, values = None, form_values(row)
    if request.method == 'GET' and row is None:
        # "Save and add another" keeps the place the teacher is working in.
        for name in ('section', 'language', 'topic'):
            values[name] = request.GET.get(name, values[name])[:60]
        values['passage'] = as_id(request.GET.get('passage', ''))
    if request.method == 'POST':
        values = posted_values(request.POST)
        passage = OrtPassage.objects.filter(id=values['passage'], is_deleted=False).first()
        try:
            if values['passage'] and passage is None:
                raise BankError(_('Выбранный текст для чтения удалён.'))
            fields = ort_bank.clean_question(dict(values, passage=passage))
            if ort_bank.has_twin(fields, row.id if row else None):
                raise BankError(_('Такой вопрос с этими вариантами уже есть в банке.'))
        except BankError as problem:
            error = str(problem)
        else:
            row = ort_bank.save_question(row, fields, request.profile, values['checked'], values['active'])
            if request.POST.get('again'):
                keep = {name: fields[name] for name in ('section', 'language', 'topic')}
                keep.update(passage=fields['passage_id'] or '', saved=row.id)
                return redirect('%s?%s' % (reverse('ort_bank_new'), urlencode(keep)))
            return redirect('%s?saved=1' % reverse('ort_bank_question', args=(row.id,)))
    passages = OrtPassage.objects.filter(is_deleted=False).order_by('language', 'title', 'id')
    used = 0
    if row is not None and row.id:
        used = row.attempt_count = logic.times_used(row)
    return render(request, 'ort/bank_question.html', {
        'title': _('Новый вопрос') if row is None else _('Вопрос ОРТ'), 'row': row, 'values': values,
        'error': error, 'saved': request.GET.get('saved'), 'used': used, 'letters': ort_import.LETTERS,
        'sections': list(OrtSection.objects.filter(is_deleted=False)), 'languages': ORT_LANGUAGES,
        'passages': list(passages), 'topics': list(
            OrtQuestion.objects.filter(is_deleted=False).exclude(topic='').order_by('topic')
            .values_list('topic', flat=True).distinct()[:300]),
    })


@bank_page
def texts(request):
    deleted = request.GET.get('status') == 'deleted'
    rows = OrtPassage.objects.filter(is_deleted=deleted).annotate(
        size=Count('questions', filter=Q(questions__is_deleted=False))).order_by('language', 'title', 'id')
    rows = list(rows)
    for row in rows:
        row.mine_to_delete = ort_bank.can_delete(request.user, row)
    return render(request, 'ort/bank_texts.html', {
        'title': _('Тексты для чтения'), 'rows': rows, 'deleted': deleted,
        'error': _('Сначала удалите вопросы этого текста.') if request.GET.get('busy') else None,
    })


@bank_page
def text(request, passage_id=None):
    row = None
    if passage_id is not None:
        row = get_object_or_404(OrtPassage, id=passage_id)
    error = None
    values = {'language': row.language if row else 'ru', 'title': row.title if row else '',
              'text': row.text if row else ''}
    if request.method == 'POST':
        action = request.POST.get('action', 'save')
        if row is not None and action in ('delete', 'restore'):
            if not ort_bank.can_delete(request.user, row):
                raise Http404()
            if action == 'delete' and row.questions.filter(is_deleted=False).exists():
                return redirect('%s?busy=1' % reverse('ort_bank_texts'))
            OrtPassage.objects.filter(id=row.id).update(is_deleted=action == 'delete', edited_at=timezone.now(),
                                                        edited_by=request.profile)
            return redirect('ort_bank_texts')
        values = {name: request.POST.get(name, '') for name in ('language', 'title', 'text')}
        try:
            ort_bank.save_passage(row, values, request.profile)
        except BankError as problem:
            error = str(problem)
        else:
            return redirect('ort_bank_texts')
    return render(request, 'ort/bank_text.html', {
        'title': _('Текст для чтения'), 'row': row, 'values': values, 'error': error, 'languages': ORT_LANGUAGES,
    })


@bank_page
def sections(request):
    if not ort_bank.is_admin(request.user):
        raise Http404()
    error = None
    if request.method == 'POST':
        try:
            change_sections(request.POST)
        except BankError as problem:
            error = str(problem)
        else:
            return redirect('%s?saved=1' % reverse('ort_bank_sections'))
    sizes = dict(OrtQuestion.objects.filter(is_deleted=False).values_list('section').annotate(c=Count('id'))
                 .order_by())
    rows = list(OrtSection.objects.all())
    for row in rows:
        row.size = sizes.get(row.key, 0)
    return render(request, 'ort/bank_sections.html', {
        'title': _('Разделы ОРТ'), 'rows': [r for r in rows if not r.is_deleted],
        'removed': [r for r in rows if r.is_deleted], 'minutes': logic.mock_minutes(), 'error': error,
        'saved': request.GET.get('saved'),
    })


def change_sections(post):
    action = post.get('action')
    if action == 'minutes':
        value = post.get('minutes', '')
        if not re.match(r'^[0-9]{1,3}$', value) or not 5 <= int(value) <= 300:
            raise BankError(_('Время пробного теста — от 5 до 300 минут.'))
        MiscConfig.objects.update_or_create(key=logic.MINUTES_KEY, defaults={'value': value})
        return
    row = None
    if action != 'add':
        row = get_object_or_404(OrtSection, id=as_id(post.get('id', '')))
    if action == 'delete':
        if OrtQuestion.objects.filter(section=row.key, is_deleted=False).exists():
            raise BankError(_('В разделе есть вопросы. Удалите или перенесите их, либо скройте раздел.'))
        row.is_deleted = True
    elif action == 'restore':
        row.is_deleted = False
    elif action in ('add', 'save'):
        if row is None:
            row = OrtSection(key=ort_bank.new_key(OrtSection, 's')[:10])
        row.title_ru = ort_bank.clean_text(post.get('title_ru'), 80, _('Название по-русски'))
        row.title_ky = ort_bank.clean_text(post.get('title_ky'), 80, _('Название по-кыргызски'), required=False)
        row.title_en = ort_bank.clean_text(post.get('title_en'), 80, _('Название по-английски'), required=False)
        row.order = min(as_id(post.get('order', '')), 1000)
        row.mock_count = min(as_id(post.get('mock_count', '')), 100)
        row.is_hidden = bool(post.get('hidden'))
    else:
        raise Http404()
    row.save()


@bank_page
def import_page(request):
    result, error = None, None
    language = request.POST.get('language') if request.POST.get('language') in dict(ORT_LANGUAGES) else 'ru'
    check_only = bool(request.POST.get('check_only'))
    if request.method == 'POST':
        upload = request.FILES.get('file')
        try:
            if upload is None:
                raise BankError(_('Выберите файл.'))
            result = ort_import.import_rows(ort_import.read_rows(upload), language, request.profile, check_only)
        except BankError as problem:
            error = str(problem)
    return render(request, 'ort/bank_import.html', {
        'title': _('Импорт вопросов'), 'result': result, 'error': error, 'language': language,
        'check_only': check_only, 'languages': ORT_LANGUAGES, 'max_rows': ort_import.MAX_ROWS,
        'columns': ort_import.COLUMNS,
    })


@bank_page
def import_template(request):
    response = HttpResponse(ort_import.template_bytes(),
                            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename="ort-questions.xlsx"'
    return response
