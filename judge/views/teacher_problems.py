""""My problems": a teacher creates, changes and deletes their own problems on the site."""
import re
from functools import wraps

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Exists, OuterRef, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _, gettext_lazy
from django.views.decorators.http import require_GET

from judge.models import Problem, ProblemData, ProblemType, Solution, Submission
from judge.models.problem import disallowed_characters_validator
from judge.user_translations import gettext as user_gettext
from judge.utils import teacher_problems as logic
from judge.utils.statement_pdf import set_statement_pdf, validate_pdf

CATEGORY_CHOICES = [
    ('training', gettext_lazy('Тренировочные задачи')),
    ('olympiad', gettext_lazy('Олимпиадные задачи')),
]
CHECKER_CHOICES = [
    ('standard', gettext_lazy('Обычное (пробелы в конце строк не важны)')),
    ('floats', gettext_lazy('Вещественные числа (точность 6 знаков)')),
]
MAX_STATEMENT = 100000
RAW_TAGS = re.compile(r'<[\s/]*(?:style|noscript)(?![a-z])|\bstyle\s*=', re.I)


def topic_choices():
    names = dict(ProblemType.objects.filter(name__in=logic.TOPICS).values_list('name', 'full_name'))
    return [(key, user_gettext(names[key])) for key in logic.TOPICS if key in names]


class TeacherProblemForm(forms.Form):
    name = forms.CharField(label=gettext_lazy('Название'), max_length=100,
                           validators=[disallowed_characters_validator])
    description = forms.CharField(
        label=gettext_lazy('Условие'), max_length=MAX_STATEMENT, validators=[disallowed_characters_validator],
        widget=forms.Textarea(attrs={'rows': 18}),
        help_text=gettext_lazy('Markdown. Формулы: ~n \\le 10^5~. Опишите вход, выход и приведите пример.'))
    category = forms.ChoiceField(label=gettext_lazy('Категория'), choices=CATEGORY_CHOICES)
    topics = forms.MultipleChoiceField(label=gettext_lazy('Темы'), widget=forms.CheckboxSelectMultiple)
    time_limit = forms.FloatField(label=gettext_lazy('Лимит времени, секунд'), min_value=0.1, max_value=10,
                                  initial=1, help_text=gettext_lazy('Один для всех языков.'))
    memory_mb = forms.IntegerField(label=gettext_lazy('Лимит памяти, МБ'), min_value=16, max_value=512,
                                   initial=256)
    checker = forms.ChoiceField(label=gettext_lazy('Сравнение ответов'), choices=CHECKER_CHOICES)
    archive = forms.FileField(
        label=gettext_lazy('Архив с тестами (.zip)'), required=False,
        widget=forms.FileInput(attrs={'accept': '.zip'}),
        help_text=gettext_lazy('Файлы 1.in и 1.out, 2.in и 2.out… До 200 тестов и 64 МБ. Все тесты равноценны.'))
    statement_pdf = forms.FileField(
        label=gettext_lazy('Условие в PDF'), required=False, validators=[validate_pdf],
        widget=forms.FileInput(attrs={'accept': '.pdf,application/pdf'}),
        help_text=gettext_lazy('Необязательно. Например, скан условия с бумажной олимпиады. До 10 МБ.'))
    remove_pdf = forms.BooleanField(label=gettext_lazy('Убрать PDF-условие'), required=False)
    is_public = forms.BooleanField(label=gettext_lazy('Видна всем в архиве задач'), required=False)
    editorial = forms.CharField(
        label=gettext_lazy('Разбор'), max_length=MAX_STATEMENT, required=False,
        validators=[disallowed_characters_validator], widget=forms.Textarea(attrs={'rows': 10}),
        help_text=gettext_lazy('Как решать задачу. Можно оставить пустым.'))
    editorial_public = forms.BooleanField(label=gettext_lazy('Показывать разбор всем'), required=False)

    def __init__(self, *args, record=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.record = record
        self.tests = None
        self.fields['topics'].choices = topic_choices()
        data = self.data_object()
        current = logic.current_checker(data)
        if current not in logic.CHECKERS:
            self.fields['checker'].choices = CHECKER_CHOICES + [(current, gettext_lazy('Особая проверка (оставить)'))]
        if record is not None and not self.is_bound:
            problem = record.problem
            group = problem.group.name
            self.initial.update({
                'name': problem.name, 'description': problem.description,
                'category': group if group in logic.CATEGORIES else 'training',
                'topics': list(problem.types.values_list('name', flat=True)),
                'time_limit': problem.time_limit, 'memory_mb': problem.memory_limit // 1024,
                'checker': current, 'is_public': problem.is_public,
            })
            solution = Solution.objects.filter(problem=problem).first()
            if solution is not None:
                self.initial.update({'editorial': solution.content, 'editorial_public': solution.is_public})

    def clean_editorial(self):
        text = self.cleaned_data['editorial']
        if RAW_TAGS.search(text):
            raise forms.ValidationError(_('Теги <style>, <noscript> и атрибут style в условии не разрешены.'))
        return text

    def clean_description(self):
        text = self.cleaned_data['description']
        # Rendering already strips scripts and event handlers. What it still lets through is not for teachers:
        # <style> and style="..." can repaint the page or cover it with a fake form, and <noscript> confuses
        # HTML sanitizers.
        if RAW_TAGS.search(text):
            raise forms.ValidationError(_('Теги <style>, <noscript> и атрибут style в условии не разрешены.'))
        return text

    def data_object(self):
        if self.record is None:
            return None
        return ProblemData.objects.filter(problem=self.record.problem).first()

    def clean_archive(self):
        upload = self.cleaned_data.get('archive')
        if upload:
            if not upload.name.lower().endswith('.zip'):
                raise forms.ValidationError(_('Тесты загружаются zip-архивом.'))
            try:
                self.tests = logic.read_tests(upload)
            except logic.TestsError as error:
                raise forms.ValidationError(str(error))
        elif self.record is None:
            raise forms.ValidationError(_('Приложите архив с тестами.'))
        return upload


def teacher_page(view):
    """Signed-in teachers (and superusers) only; for everybody else the section does not exist."""
    @login_required
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not (request.profile.has_teacher_right('problems') or request.user.is_superuser) or request.profile.mute:
            raise Http404()
        return view(request, *args, **kwargs)
    return wrapped


def own_record(request, problem):
    """Somebody else's problem answers exactly like a problem that does not exist."""
    return get_object_or_404(logic.own_records(request.profile), problem__code=problem)


PROBLEMS_PER_PAGE = 30


@teacher_page
def my_problems(request):
    """A teacher sees the problems they made here. A superuser sees every problem of the site (the archive is not
    made in this section), the ones where they are an author or curator first. Search by code or name; the next
    page comes by infinite scroll."""
    query = request.GET.get('q', '').strip()[:100]
    if request.user.is_superuser:
        problems = Problem.objects.select_related('group', 'teacher_record')
        if query:
            problems = problems.filter(Q(code__icontains=query) | Q(name__icontains=query))
        problems = problems.annotate(
            by_author=Exists(Problem.authors.through.objects.filter(problem=OuterRef('pk'), profile=request.profile)),
            by_curator=Exists(Problem.curators.through.objects.filter(problem=OuterRef('pk'), profile=request.profile)),
        ).order_by('-by_author', '-by_curator', '-id')
    else:
        problems = Problem.objects.filter(teacher_record__in=logic.own_records(request.profile)) \
            .select_related('group', 'teacher_record')
        if query:
            problems = problems.filter(Q(code__icontains=query) | Q(name__icontains=query))
        problems = problems.order_by('-teacher_record__created', '-id')
    page = Paginator(problems, PROBLEMS_PER_PAGE).get_page(request.GET.get('page'))
    rows = list(page.object_list)
    counts = dict(Submission.objects.filter(problem__in=rows).values_list('problem').annotate(n=Count('id')))
    owned = set(logic.own_records(request.profile).filter(problem__in=rows).values_list('problem_id', flat=True))
    for problem in rows:
        problem.solutions = counts.get(problem.id, 0)
        problem.is_own = problem.id in owned
    return render(request, 'teacher/problems.html', {
        'title': _('Мои задачи'), 'rows': rows, 'page': page, 'query': query,
        'categories': dict(CATEGORY_CHOICES), 'flash': list(messages.get_messages(request)),
    })


def form_page(request, record=None):
    form = TeacherProblemForm(request.POST or None, request.FILES or None, record=record)
    locked = record is not None and logic.in_unfinished_contest(record.problem)
    if request.method == 'POST' and not locked and form.is_valid():
        if record is None and logic.own_records(request.profile).count() >= logic.MAX_PROBLEMS:
            form.add_error(None, _('Слишком много задач. Удалите ненужные.'))
        else:
            problem = logic.save_problem(request.profile, form.cleaned_data, form.tests,
                                         record.problem if record else None)
            set_statement_pdf(problem, form.cleaned_data.get('statement_pdf'), form.cleaned_data.get('remove_pdf'))
            data = ProblemData.objects.filter(problem=problem).first()
            if data is not None and data.feedback:
                messages.error(request, _('Задача сохранена, но тесты не приняты: %s') % data.feedback)
            else:
                messages.success(request, _('Задача сохранена.'))
            return redirect('my_problem_edit', problem.code)

    data = form.data_object()
    return render(request, 'teacher/problem_form.html', {
        'title': _('Новая задача') if record is None else _('Правка задачи'), 'form': form, 'record': record,
        'locked': locked, 'tests_count': record.problem.cases.filter(type='C').count() if record else 0,
        'has_archive': bool(data and data.zipfile), 'feedback': data.feedback if data else '',
        'has_pdf': bool(record and record.problem.statement_pdf),
        'flash': list(messages.get_messages(request)),
    })


@teacher_page
def new_problem(request):
    return form_page(request)


@teacher_page
def edit_problem(request, problem):
    return form_page(request, own_record(request, problem))


@teacher_page
def delete_problem(request, problem):
    record = own_record(request, problem)
    locked = logic.in_unfinished_contest(record.problem)
    if request.method == 'POST' and not locked:
        name = record.problem.name
        if logic.delete_problem(record) == 'hidden':
            messages.success(request, _('Задача «%s» скрыта. Решения и баллы сохранены.') % name)
        else:
            messages.success(request, _('Задача «%s» удалена.') % name)
        return redirect('my_problems')
    return render(request, 'teacher/problem_delete.html', {
        'title': _('Удаление задачи'), 'record': record, 'locked': locked,
        'will_hide': logic.is_needed_by_others(record.problem, request.profile),
    })


@require_GET
@teacher_page
def download_tests(request, problem):
    record = own_record(request, problem)
    data = get_object_or_404(ProblemData, problem=record.problem)
    if not data.zipfile:
        raise Http404()
    try:
        handle = data.zipfile.open('rb')
    except OSError:
        raise Http404()
    return FileResponse(handle, as_attachment=True, filename='%s-tests.zip' % record.problem.code,
                        content_type='application/zip')


def teacher_record_of(user, problem):
    """The record that lets `user` edit `problem` in "My problems", or None."""
    if not user.is_authenticated or not (user.profile.has_teacher_right('problems') or user.is_superuser):
        return None
    return logic.own_records(user.profile).filter(problem=problem).first()
