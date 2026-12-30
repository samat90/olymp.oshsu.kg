"""Courses, teacher side: creating, the program and lesson editor, gradebook, grading, export, copy and delete."""
import os
from io import BytesIO

from django.contrib.auth.decorators import login_required
from django.core.files.base import ContentFile
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q, Value
from django.db.models.functions import Coalesce, Concat, Lower, NullIf, Trim
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _, gettext_lazy
from django.views.decorators.http import require_POST

from judge.models import Course, CourseBlock, CourseEnrollment, CourseLesson, CourseMaterial, CourseModule, \
    CourseGradeChange, CourseOption, CourseQuestion, CourseWork, Exam, Problem, SolutionCheck, Submission
from judge.models.course import new_key, youtube_id
from judge.utils import code_tests, course_classes, course_exams, course_grader, course_hosting, \
    course_logic as logic, course_revoke, course_requests, course_rules, feedback, grade_history, gradebook, projects, \
    solution_checks, srsp, work_checks
from judge.utils import quiz_images as images
from judge.utils.excel import safe_cell
from judge.views.course import can_teach, get_course, get_led_course, guard_write, message, section_closed

FILE_MAX = 25 * 1024 * 1024
FILE_EXT = {'.pdf', '.doc', '.docx', '.odt', '.xls', '.xlsx', '.ods', '.ppt', '.pptx', '.zip', '.7z', '.rar', '.txt',
            '.md', '.csv', '.json', '.png', '.jpg', '.jpeg', '.gif', '.webp', '.py', '.cpp', '.c', '.h', '.java',
            '.cs', '.js', '.go', '.kt', '.pas', '.ipynb', '.sql', '.mp3', '.mp4', '.webm'}
GRADE_PAGE = 40
STUDENT_PAGE = 40


class EditError(Exception):
    pass


def number(value, low, high, default):
    try:
        return min(high, max(low, int(float(str(value).replace(',', '.')))))
    except (TypeError, ValueError, OverflowError):
        return default


def checked(request, name):
    return request.POST.get(name) in ('1', 'on', 'true', 'yes')


def read_datetime(request, name):
    raw = request.POST.get(name, '').strip()
    if not raw:
        return None
    try:
        naive = timezone.datetime.strptime(raw, '%Y-%m-%dT%H:%M')
    except ValueError:
        raise EditError(_('Неверная дата.'))
    return timezone.make_aware(naive)


def store_image(instance, field, upload):
    """Re-encodes a picture with Pillow (no scripts, limited size) and stores it in the model's folder."""
    try:
        data, ext = images.process(upload)
    except images.ImageError as error:
        raise EditError(str(error))
    old = getattr(instance, field)
    getattr(instance, field).save('image.' + ext, ContentFile(data), save=False)
    if old and old.name != getattr(instance, field).name:
        images.delete_file(old)


def store_file(instance, field, upload):
    ext = os.path.splitext(upload.name)[1].lower()
    if ext not in FILE_EXT:
        raise EditError(_('Этот тип файла не принимается.'))
    if upload.size > FILE_MAX:
        raise EditError(_('Файл больше 25 МБ.'))
    old = getattr(instance, field)
    getattr(instance, field).save(upload.name, upload, save=False)
    if old and old.name != getattr(instance, field).name:
        images.delete_file(old)


def clone_file(field):
    """A copy of a stored file, so that a copied course never shares files with the original."""
    if not field:
        return None
    try:
        with field.open('rb') as handle:
            return ContentFile(handle.read(), name=os.path.basename(field.name))
    except (FileNotFoundError, ValueError):
        return None


def renumber(items, target_id, direction):
    """Move the item with `target_id` one step up or down within an ordered list and renumber."""
    items = list(items)
    ids = [x.id for x in items]
    if target_id not in ids:
        return
    i = ids.index(target_id)
    j = i - 1 if direction == 'up' else i + 1
    if 0 <= j < len(items):
        items[i], items[j] = items[j], items[i]
    for n, item in enumerate(items):
        if item.order != n:
            type(item).objects.filter(id=item.id).update(order=n)


def new_order(queryset):
    last = queryset.order_by('-order').values_list('order', flat=True).first()
    return 0 if last is None else last + 1


# ---------------------------------------------------------------- create and edit

@login_required
def new_course(request):
    if not can_teach(request.user):
        return message(request, _('Создавать курсы могут только преподаватели.'),
                       reverse('course_catalog'), 403)
    if request.method == 'POST':
        blocked = guard_write(request)
        if blocked:
            return blocked
        title = request.POST.get('title', '').strip()[:120]
        if not title:
            return message(request, _('Назовите курс.'), reverse('course_new'))
        # The field is required in the form; a request without it gets the author's name, never an empty teacher.
        instructor = ' '.join(request.POST.get('instructor_name', '').split())[:200] or \
            logic.full_name(request.user) or request.user.get_username()
        language = request.POST.get('language')
        kind = request.POST.get('kind', '')
        kind = kind if kind in dict(Course.KINDS) else ''
        course = Course.objects.create(
            author=request.profile, title=title, subject=request.POST.get('subject', '').strip()[:60],
            instructor_name=instructor, kind=kind, auto_mode=not kind, pass_percent=0 if kind else 60,
            language=language if language in dict(Course.LANGUAGES) else 'ru', key=new_key())
        # A subject with marks goes to its marking settings first.
        if kind:
            return redirect(reverse('course_system', args=[course.key]) + '?s=grading')
        return redirect('course_edit', key=course.key)
    return render(request, 'courses/new.html', {
        'title': _('Новый курс'), 'languages': Course.LANGUAGES, 'kinds': Course.KINDS,
        'instructor_default': logic.full_name(request.user) or request.user.get_username()})


@login_required
def edit(request, key):
    course = get_course(request, key, edit=True)
    lessons = logic.ordered_lessons(course, drafts=True)
    counts = dict(CourseLesson.objects.filter(course=course).annotate(n=Count('blocks')).values_list('id', 'n'))
    groups, index = [], {}
    for module in course.modules.all():
        index[module.id] = (module, [])
    flat = []
    for item in lessons:
        item.block_count = counts.get(item.id, 0)
        (index[item.module_id][1] if item.module_id in index else flat).append(item)
    return render(request, 'courses/edit.html', {
        'title': course.title, 'course': course, 'flat': flat, 'modules': list(index.values()), 'groups': groups,
        'pending': logic.pending_works().filter(block__lesson__course=course).count(),
        'disabled': section_closed(), 'lesson_count': len(lessons),
        'learners': course.enrollments_count, 'can_delete': course.can_delete(request.user),
        'requests': course_requests.pending(course).count(),
    })


@login_required
def edit_lesson(request, key, lesson_id):
    course = get_course(request, key, edit=True)
    lesson = get_object_or_404(CourseLesson, id=lesson_id, course=course)
    blocks = list(lesson.blocks.select_related('exam').prefetch_related('questions__options'))

    def local(dt):
        return timezone.localtime(dt).strftime('%Y-%m-%dT%H:%M') if dt else ''

    cfg = gradebook.config(course)
    return render(request, 'courses/lesson_edit.html', {
        'title': lesson.title, 'course': course, 'lesson': lesson, 'blocks': blocks, 'types': CourseBlock.TYPES,
        'modules': course.modules.all(), 'open_at': local(lesson.open_at), 'deadline': local(lesson.deadline),
        'qtypes': CourseQuestion.TYPES, 'disabled': section_closed(),
        'works': gradebook.kind_choices(cfg, lesson.work), 'kind_title': gradebook.kind_title(cfg, lesson.work),
        'periods': cfg['periods'], 'period_names': period_names(course, cfg),
        'cfgs': {b.id: step_form(course, lesson, b) for b in blocks},
        'exams': exam_choices(request, blocks), 'may_create_exam': Exam.may_create(request.user),
        'error': request.GET.get('error', '')[:200],
    })


def period_names(course, cfg):
    """[(number, name)] of the parts a lesson can belong to; 0 is none."""
    names = [p['title'] for p in cfg['parts']] if cfg['show'] == 'points' else []
    return [(0, '—')] + [(n, names[n - 1] if n <= len(names) else str(n)) for n in range(1, cfg['periods'] + 1)]


def step_form(course, lesson, block):
    """What the editor shows for a step: its own values (empty = inherited) and what is inherited."""
    own = course_rules.own(block.data, course_rules.STEP_KEYS)
    return {'own': {key: int(value) for key, value in own.items()},
            'above': course_rules.of_lesson(course, lesson),
            'pass_percent': logic.block_setting(block, 'pass_percent', 100 if block.type == CourseBlock.PROBLEM else 0),
            'allow_text': logic.block_setting(block, 'allow_text', True),
            'allow_file': logic.block_setting(block, 'allow_file', True),
            'code': code_form(block) if block.type == CourseBlock.ASSIGNMENT else None,
            'project': project_form(block) if block.type == CourseBlock.ASSIGNMENT else None,
            'hosting': course_hosting.is_hosting(block),
            'srsp': srsp_form(block) if block.type == CourseBlock.ASSIGNMENT else None}


def criteria_text(rows):
    return '\n'.join('%s; %s' % (c['name'], grade_history.number(c['points'])) for c in rows or [])


def read_criteria(text):
    """[{'name', 'points'}] from lines «name; points» (a line without points gives 1)."""
    rules = []
    for line in text.splitlines()[:20]:
        name, _sep, points = line.rpartition(';')
        if not name.strip():
            name, points = points, '1'
        try:
            value = max(float(points.replace(',', '.')), 0.0)
        except ValueError:
            value = 1.0
        if name.strip():
            rules.append({'name': name.strip()[:200], 'points': value})
    return rules


def srsp_form(block):
    found = [dict(v) for v in srsp.variants(block)]
    if len(found) < srsp.MAX_VARIANTS:
        found.append({'title': '', 'text': ''})
    return {'criteria': criteria_text(srsp.criteria(block)), 'variants': found,
            'code_answer': srsp.code_answer(block)}


def srsp_settings(post):
    found = []
    for n in range(srsp.MAX_VARIANTS):
        if 'sv%d_title' % n not in post:
            break
        item = {'title': post.get('sv%d_title' % n, '').strip()[:120],
                'text': post.get('sv%d_text' % n, '').replace('\r\n', '\n').strip()[:10000]}
        if item['title'] or item['text']:
            found.append(item)
    return {'criteria': read_criteria(post.get('a_criteria', ''))[:srsp.MAX_CRITERIA], 'variants': found,
            'code_answer': post.get('code_answer') == '1'}


PART_NAMES = (('tests', gettext_lazy('Скрытые тесты')), ('requirements', gettext_lazy('Требования')),
              ('own_tests', gettext_lazy('Свои тесты')), ('review', gettext_lazy('Проверка ИИ')),
              ('explain', gettext_lazy('Объяснение кода')))


def project_form(block):
    data = block.data or {}
    found = [dict(t) for t in projects.topics(block)]
    if len(found) < projects.MAX_TOPICS:
        found.append({'title': '', 'text': '', 'tests': ''})
    raw = data.get('parts') or projects.DEFAULT_PARTS
    return {'on': projects.is_project(block), 'attempts': projects.attempts_allowed(block),
            'per_group': projects.per_group(block), 'topics': found, 'part_names': PART_NAMES,
            'parts': {key: raw.get(key, 0) for key in projects.PART_KEYS},
            'criteria': criteria_text(data.get('criteria'))}


def project_settings(post):
    """The settings of a project step from the editor's form; broken hidden tests are refused."""
    found = []
    for n in range(projects.MAX_TOPICS):
        if 't%d_title' % n not in post:
            break
        item = {'title': post.get('t%d_title' % n, '').strip()[:120],
                'text': post.get('t%d_text' % n, '').replace('\r\n', '\n').strip()[:10000],
                'tests': post.get('t%d_tests' % n, '').replace('\r\n', '\n').strip('\n')[:30000]}
        if item['title']:
            if item['tests']:
                try:
                    code_tests.test_list(item['tests'])
                except code_tests.TestsBroken as error:
                    raise EditError('%s: %s' % (item['title'], error))
            found.append(item)
    rules = read_criteria(post.get('criteria', ''))
    parts = {}
    for key in projects.PART_KEYS:
        try:
            parts[key] = max(0.0, min(float(post.get('part_' + key, '0').replace(',', '.')), 1000.0))
        except ValueError:
            parts[key] = 0.0
    if not sum(parts.values()):
        raise EditError(_('Распределите баллы проекта по частям.'))
    return {'mode': projects.MODE, 'topics': found, 'criteria': rules, 'parts': parts,
            'attempts': number(post.get('p_attempts'), 1, projects.MAX_ATTEMPTS, projects.DEFAULT_ATTEMPTS),
            'per_group': number(post.get('per_group'), 0, 50, 0), 'allow_text': False, 'allow_file': True}


def exam_choices(request, blocks):
    """The tests a step can link to: the teacher's own and those already linked in this lesson."""
    if not any(block.type == CourseBlock.EXAM for block in blocks):
        return []
    found = list(course_exams.available_exams(request.profile)[:200])
    known = {exam.id for exam in found}
    found += [block.exam for block in blocks if block.exam_id and block.exam_id not in known]
    return found


def code_form(block):
    data = block.data or {}
    variants = [dict(item) for item in data.get('variants') or []]
    if len(variants) < code_tests.MAX_VARIANTS:
        variants.append({'title': '', 'text': '', 'starter': '', 'tests': ''})
    return {'on': data.get('mode') == 'code', 'tests': data.get('tests', ''), 'starter': data.get('starter', ''),
            'attempts': code_tests.attempts_allowed(block), 'variants': variants}


# ---------------------------------------------------------------- actions (one POST endpoint, one handler each)

def act_module_add(request, course):
    title = request.POST.get('title', '').strip()[:120]
    if not title:
        raise EditError(_('Назовите модуль.'))
    CourseModule.objects.create(course=course, title=title, order=new_order(course.modules))


def get_module(course, request):
    return get_object_or_404(CourseModule, id=number(request.POST.get('module'), 0, 10 ** 9, 0), course=course)


def act_module_save(request, course):
    module = get_module(course, request)
    title = request.POST.get('title', '').strip()[:120]
    if title:
        module.title = title
        module.save(update_fields=['title'])


def act_module_delete(request, course):
    # Lessons of a deleted module stay in the course, outside modules.
    get_module(course, request).delete()


def act_module_move(request, course):
    module = get_module(course, request)
    renumber(course.modules.all(), module.id, request.POST.get('dir'))


def get_lesson(course, request, name='lesson'):
    return get_object_or_404(CourseLesson, id=number(request.POST.get(name), 0, 10 ** 9, 0), course=course)


def act_lesson_add(request, course):
    title = request.POST.get('title', '').strip()[:160] or _('Новый урок')
    module = None
    if request.POST.get('module'):
        module = get_module(course, request)
    siblings = CourseLesson.objects.filter(course=course, module=module)
    lesson = CourseLesson.objects.create(course=course, module=module, title=title, order=new_order(siblings),
                                         is_draft=True)
    return reverse('course_edit_lesson', args=[course.key, lesson.id])


def act_lesson_save(request, course):
    lesson = get_lesson(course, request)
    post = request.POST
    title = post.get('title', '').strip()[:160]
    if not title:
        raise EditError(_('Назовите урок.'))
    lesson.title = title
    module = None
    if post.get('module'):
        module = get_module(course, request)
    if module != lesson.module:
        lesson.module = module
        lesson.order = new_order(CourseLesson.objects.filter(course=course, module=module))
    lesson.is_draft = checked(request, 'is_draft')
    cfg = gradebook.config(course)
    lesson.period = number(post.get('period'), 0, max(cfg['periods'], gradebook.MAX_PERIODS), lesson.period)
    if 'work' in post and (post['work'] == '' or post['work'] in dict(gradebook.all_kinds(cfg))):
        lesson.work = post['work']
    lesson.is_required = checked(request, 'is_required')
    lesson.mark_required = checked(request, 'mark_required')
    lesson.open_at = read_datetime(request, 'open_at')
    lesson.deadline = read_datetime(request, 'deadline')
    lesson.save()
    return reverse('course_edit_lesson', args=[course.key, lesson.id])


def act_lesson_publish(request, course):
    """Open or hide a lesson from the program list."""
    lesson = get_lesson(course, request)
    lesson.is_draft = not lesson.is_draft
    lesson.save(update_fields=['is_draft'])


def act_lesson_delete(request, course):
    get_lesson(course, request).delete()


def act_lesson_move(request, course):
    lesson = get_lesson(course, request)
    siblings = CourseLesson.objects.filter(course=course, module=lesson.module).order_by('order', 'id')
    renumber(siblings, lesson.id, request.POST.get('dir'))


def get_block(course, request):
    return get_object_or_404(CourseBlock, id=number(request.POST.get('block'), 0, 10 ** 9, 0), lesson__course=course)


def back_lesson(course, lesson_id, anchor=''):
    return reverse('course_edit_lesson', args=[course.key, lesson_id]) + anchor


def act_block_add(request, course):
    lesson = get_lesson(course, request)
    kind = request.POST.get('type')
    if kind not in dict(CourseBlock.TYPES):
        raise Http404()
    block = CourseBlock.objects.create(lesson=lesson, type=kind, order=new_order(lesson.blocks),
                                       points=10, data={})
    if kind == CourseBlock.TEST:
        question = CourseQuestion.objects.create(block=block, text=_('Вопрос'), type=CourseQuestion.SINGLE)
        CourseOption.objects.bulk_create([CourseOption(question=question, order=0, text=_('Верный ответ'),
                                                       is_correct=True),
                                          CourseOption(question=question, order=1, text=_('Неверный ответ'))])
    return back_lesson(course, lesson.id, '#block-%d' % block.id)


def act_block_save(request, course):
    block = get_block(course, request)
    post = request.POST
    block.title = post.get('title', '').strip()[:200]
    block.text = post.get('text', '').strip()[:30000]
    block.is_required = checked(request, 'is_required')
    if 'work' in post and (post['work'] == '' or post['work'] in dict(gradebook.all_kinds(gradebook.config(course)))):
        block.work = post['work']
    data = dict(block.data or {})
    if block.type == CourseBlock.VIDEO:
        raw = post.get('video', '').strip()
        block.youtube_id = youtube_id(raw)
        if raw and not block.youtube_id:
            raise EditError(_('Это не ссылка на YouTube.'))
    elif block.type == CourseBlock.IMAGE:
        if post.get('remove_image') and block.image:
            images.delete_file(block.image)
            block.image = ''
        if request.FILES.get('image'):
            store_image(block, 'image', request.FILES['image'])
    elif block.type == CourseBlock.FILE:
        if request.FILES.get('file'):
            store_file(block, 'file', request.FILES['file'])
    elif block.type == CourseBlock.TEST:
        data = course_rules.replaced(data, post, course_rules.STEP_KEYS)
    elif block.type == CourseBlock.ASSIGNMENT:
        block.points = number(post.get('points'), 1, 1000, 10)
        data.update(pass_percent=number(post.get('pass_percent'), 0, 100, 0), allow_text=checked(request, 'allow_text'),
                    allow_file=checked(request, 'allow_file'))
        if post.get('mode') == 'code':
            data.update(code_settings(post, block.text))
        elif post.get('mode') == projects.MODE:
            data.update(project_settings(post))
        elif post.get('mode') == course_hosting.MODE:
            data.update(course_hosting.settings())
        elif 'mode' in post:
            data.pop('mode', None)
            data.update(srsp_settings(post))
            if data['code_answer']:
                data['allow_text'] = True
        if not data['allow_text'] and not data['allow_file']:
            raise EditError(_('Нужен хотя бы один способ ответа: текст или файл.'))
    elif block.type == CourseBlock.PROBLEM:
        code = post.get('problem_code', '').strip()
        block.problem = None
        if code:
            problem = Problem.objects.filter(code=code).first()
            if problem is None or not problem.is_accessible_by(request.user):
                raise EditError(_('Задача не найдена: %s') % code)
            block.problem = problem
        block.points = number(post.get('points'), 1, 1000, 10)
        data.update(pass_percent=number(post.get('pass_percent'), 1, 100, 100))
    elif block.type == CourseBlock.EXAM:
        block.points = number(post.get('points'), 0, 1000, 10)
        data.update(pass_percent=number(post.get('pass_percent'), 0, 100, 0))
        choice = post.get('exam', '')
        if choice == 'new' or choice.isdigit() and int(choice) != block.exam_id:
            if not Exam.may_create(request.user):
                raise EditError(_('Создавать тесты могут преподаватели с доступом от администратора.'))
        if choice == 'new':
            block.data = data
            block.save()
            course_exams.create_for(block, request.profile)
            return back_lesson(course, block.lesson_id, '#block-%d' % block.id)
        if choice == '':
            block.exam = None
        elif choice.isdigit() and int(choice) != block.exam_id:
            exam = course_exams.available_exams(request.profile).filter(id=int(choice)).first() \
                if not request.user.is_superuser else Exam.objects.filter(id=int(choice), is_deleted=False).first()
            if exam is None:
                raise EditError(_('Тест не найден.'))
            block.exam = exam
    block.data = data
    block.save()
    return back_lesson(course, block.lesson_id, '#block-%d' % block.id)


def code_settings(post, text):
    """The settings of a task checked by hidden tests, from the step's form; broken tests are refused."""
    tests = post.get('tests', '').replace('\r\n', '\n')[:30000]
    variants = []
    for n in range(code_tests.MAX_VARIANTS):
        if 'v%d_tests' % n not in post:
            break
        item = {key: post.get('v%d_%s' % (n, key), '').replace('\r\n', '\n').strip('\n')[:30000]
                for key in ('title', 'text', 'starter', 'tests')}
        item['title'] = item['title'].strip()[:120]
        if item['tests'] or item['text']:
            variants.append(item)
    try:
        for source in [tests] + [item['tests'] for item in variants if item['tests']]:
            code_tests.test_list(source)
    except code_tests.TestsBroken as error:
        raise EditError(str(error))
    return {'mode': 'code', 'tests': tests, 'starter': post.get('starter', '').replace('\r\n', '\n')[:30000],
            'attempts': number(post.get('attempts'), 1, code_tests.MAX_ATTEMPTS, code_tests.DEFAULT_ATTEMPTS),
            'variants': variants, 'allow_text': True, 'allow_file': False}


def act_block_delete(request, course):
    block = get_block(course, request)
    lesson_id = block.lesson_id
    for field in (block.image, block.file):
        images.delete_file(field)
    block.delete()
    return back_lesson(course, lesson_id)


def act_block_move(request, course):
    block = get_block(course, request)
    renumber(block.lesson.blocks.all(), block.id, request.POST.get('dir'))
    return back_lesson(course, block.lesson_id, '#block-%d' % block.id)


def get_question(course, request):
    return get_object_or_404(CourseQuestion, id=number(request.POST.get('question'), 0, 10 ** 9, 0),
                             block__lesson__course=course, block__type=CourseBlock.TEST)


def act_question_add(request, course):
    block = get_block(course, request)
    if block.type != CourseBlock.TEST:
        raise Http404()
    if block.questions.count() >= 100:
        raise EditError(_('Слишком много вопросов.'))
    question = CourseQuestion.objects.create(block=block, text=_('Вопрос'), order=new_order(block.questions))
    CourseOption.objects.bulk_create([CourseOption(question=question, order=0, text=_('Верный ответ'), is_correct=True),
                                      CourseOption(question=question, order=1, text=_('Неверный ответ'))])
    return back_lesson(course, block.lesson_id, '#question-%d' % question.id)


def act_question_save(request, course):
    question = get_question(course, request)
    post = request.POST
    text = post.get('text', '').strip()[:3000]
    if not text:
        raise EditError(_('Напишите вопрос.'))
    kind = post.get('qtype')
    if kind not in dict(CourseQuestion.TYPES):
        kind = question.type
    rows = []
    for i in range(12):
        option_text = post.get('opt_%d_text' % i, '').strip()[:300]
        if option_text:
            rows.append((option_text, checked(request, 'opt_%d_ok' % i)))
    if kind in (CourseQuestion.NUMBER, CourseQuestion.TEXT):
        rows = [(t, True) for t, _ok in rows]
        if not rows:
            raise EditError(_('Укажите верный ответ.'))
        if kind == CourseQuestion.NUMBER and any(logic.to_number(t) is None for t, _ok in rows):
            raise EditError(_('Ответ должен быть числом.'))
    else:
        right = sum(1 for _t, ok in rows if ok)
        if len(rows) < 2:
            raise EditError(_('Нужно минимум два варианта.'))
        if kind == CourseQuestion.SINGLE and right != 1:
            raise EditError(_('Отметьте один верный вариант.'))
        if kind == CourseQuestion.MULTI and right < 1:
            raise EditError(_('Отметьте хотя бы один верный вариант.'))
    with transaction.atomic():
        question.text, question.type = text, kind
        question.explanation = post.get('explanation', '').strip()[:2000]
        question.points = number(post.get('points'), 1, 100, 1)
        question.save()
        question.options.all().delete()
        CourseOption.objects.bulk_create([CourseOption(question=question, order=n, text=t, is_correct=ok)
                                          for n, (t, ok) in enumerate(rows)])
    return back_lesson(course, question.block.lesson_id, '#question-%d' % question.id)


def act_question_delete(request, course):
    question = get_question(course, request)
    lesson_id = question.block.lesson_id
    question.delete()
    return back_lesson(course, lesson_id)


def act_question_move(request, course):
    question = get_question(course, request)
    renumber(question.block.questions.all(), question.id, request.POST.get('dir'))
    return back_lesson(course, question.block.lesson_id, '#question-%d' % question.id)


ACTIONS = {
    'module_add': act_module_add, 'module_save': act_module_save,
    'module_delete': act_module_delete, 'module_move': act_module_move, 'lesson_add': act_lesson_add,
    'lesson_save': act_lesson_save, 'lesson_publish': act_lesson_publish, 'lesson_delete': act_lesson_delete,
    'lesson_move': act_lesson_move, 'block_add': act_block_add, 'block_save': act_block_save,
    'block_delete': act_block_delete, 'block_move': act_block_move, 'question_add': act_question_add,
    'question_save': act_question_save, 'question_delete': act_question_delete, 'question_move': act_question_move,
}


@login_required
@require_POST
def edit_do(request, key):
    course = get_course(request, key, edit=True)
    blocked = guard_write(request)
    if blocked:
        return blocked
    handler = ACTIONS.get(request.POST.get('action', ''))
    if handler is None:
        raise Http404()
    try:
        with transaction.atomic():
            target = handler(request, course)
    except EditError as error:
        return message(request, str(error), request.POST.get('back') if is_local(request.POST.get('back')) else
                       reverse('course_edit', args=[key]))
    Course.objects.filter(id=course.id).update(updated=timezone.now())
    action = request.POST.get('action', '')
    if action.endswith('_save') or action == 'lesson_publish':
        feedback.saved(request)
    elif action.endswith('_delete'):
        feedback.deleted(request)
    back = request.POST.get('back')
    return redirect(target or (back if is_local(back) else reverse('course_edit', args=[key])))


def is_local(url):
    # A path on this site only: '/\evil.example' passes a plain startswith check but browsers treat it as '//'.
    return bool(url) and url.startswith('/') and url_has_allowed_host_and_scheme(url, allowed_hosts=set())


# ---------------------------------------------------------------- learners and grading

def student_rows(course, enrollments, lessons=None, blocks=None):
    lessons = lessons if lessons is not None else logic.ordered_lessons(course)
    blocks = blocks if blocks is not None else logic.blocks_by_lesson(course)
    enrollments = list(enrollments)
    activity = logic.load_activity(enrollments, blocks)
    rows = []
    for enrollment in enrollments:
        # All of them belong to this course: do not load it again for every row.
        enrollment.course = course
        progress = logic.build_progress(enrollment, lessons, blocks, activity)
        rows.append({'enrollment': enrollment, 'progress': progress})
    return rows


def student_search(query):
    """Login, surname or name; "Иванов Иван" finds the student whose surname and name both match."""
    found = Q(profile__user__username__icontains=query)
    words = query.split()
    if words:
        found |= Q(*[Q(profile__user__last_name__icontains=w) | Q(profile__user__first_name__icontains=w)
                     for w in words])
    return found


def by_student_name(path='profile__user__'):
    """Order as the teacher sees the names: surname and name, else the login, ignoring case."""
    full = Trim(Concat(path + 'last_name', Value(' '), path + 'first_name'))
    return Lower(Coalesce(NullIf(full, Value('')), path + 'username')), path + 'username'


@login_required
def students(request, key):
    course = get_course(request, key, edit=True)
    query = request.GET.get('q', '').strip()[:60]
    visible = course_classes.visible_enrollments(course, request.user)
    enrollments = visible.select_related('profile__user')
    if query:
        enrollments = enrollments.filter(student_search(query))
    sort = request.GET.get('sort')
    enrollments = enrollments.order_by(*(by_student_name() + ('id',) if sort == 'name' else ('-joined', '-id')))
    page = Paginator(enrollments, STUDENT_PAGE).get_page(request.GET.get('page'))
    lessons = logic.ordered_lessons(course)
    rows = student_rows(course, page.object_list, lessons)
    requests = course_requests.pending(course).select_related('profile__user').order_by('created') \
        if page.number == 1 and not query else []
    return render(request, 'courses/students.html', {
        'requests': [(row, logic.student_name(row.profile.user)) for row in requests],
        'title': _('Слушатели: %s') % course.title, 'course': course, 'page': page, 'rows': rows, 'query': query,
        'lessons': lessons, 'sort': sort or 'new',
        'total': course.enrollments_count if course.sees_all_classes(request.user) else visible.count(),
        'finished': visible.filter(completed_at__isnull=False).count(),
        'pending': logic.pending_works().filter(block__lesson__course=course, enrollment__in=visible).count(),
    })


@login_required
@require_POST
def expel(request, key):
    """The team takes a learner off the course (judge.utils.course_requests.expel). A learner with a certificate
    stays: the certificate must keep its course."""
    course = get_course(request, key, edit=True)
    blocked = guard_write(request)
    if blocked:
        return blocked
    back = request.POST.get('back') if is_local(request.POST.get('back')) else reverse('course_students', args=[key])
    enrollment = get_object_or_404(course_classes.visible_enrollments(course, request.user)
                                   .select_related('profile__user', 'course'),
                                   id=number(request.POST.get('e'), 0, 10 ** 9, 0))
    if enrollment.certificate_code:
        return message(request, _('У слушателя есть сертификат курса.'), back)
    course_requests.expel(enrollment)
    feedback.saved(request)
    return redirect(back)


@login_required
@require_POST
def decide_request(request, key):
    course = get_course(request, key, edit=True)
    blocked = guard_write(request)
    if blocked:
        return blocked
    if request.POST.get('decision') == 'approve_all':
        for row in course_requests.pending(course).select_related('profile', 'course'):
            course_requests.approve(row)
        feedback.saved(request)
        return redirect('course_students', key=key)
    row = get_object_or_404(course_requests.pending(course).select_related('profile', 'course'),
                            id=number(request.POST.get('r'), 0, 10 ** 9, 0))
    if request.POST.get('decision') == 'approve':
        course_requests.approve(row)
    else:
        course_requests.reject(row, request.POST.get('reply', ''))
    feedback.saved(request)
    return redirect(reverse('course_students', args=[key]) + '#requests')


@login_required
def students_xlsx(request, key):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    course = get_course(request, key, edit=True)
    lessons = logic.ordered_lessons(course)
    blocks = logic.blocks_by_lesson(course)
    book = Workbook()
    sheet = book.active
    sheet.title = _('Слушатели')[:30]
    sheet.append([_('Пользователь'), _('Логин'), _('Записан'), _('Прогресс, %'), _('Балл, %'), _('Завершён'),
                  _('Сертификат')] +
                 [safe_cell(x.title[:30]) for x in lessons])
    green = PatternFill('solid', fgColor='C8EED9')
    enrollments = course_classes.visible_enrollments(course, request.user).select_related('profile__user') \
        .order_by(*by_student_name())
    for r, row in enumerate(student_rows(course, enrollments, lessons, blocks), 2):
        enrollment, progress = row['enrollment'], row['progress']
        sheet.append([safe_cell(logic.student_name(enrollment.profile.user)),
                      safe_cell(enrollment.profile.user.username),
                      timezone.localtime(enrollment.joined).strftime('%d.%m.%Y'),
                      progress.percent, progress.score_percent if progress.score_percent is not None else '',
                      timezone.localtime(enrollment.completed_at).strftime('%d.%m.%Y')
                      if enrollment.completed_at else '',
                      enrollment.certificate_code or ''] +
                     ['✓' if progress.complete.get(x.id) else '' for x in lessons])
        for c, lesson in enumerate(lessons, 8):
            if progress.complete.get(lesson.id):
                sheet.cell(row=r, column=c).fill = green
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    works = book.create_sheet(_('Задания')[:30])
    works.append([_('Пользователь'), _('Логин'), _('Урок'), _('Задание'), _('Сдано'), _('Статус'), _('Оценка'),
                  _('Комментарий')])
    for work in CourseWork.objects.filter(block__lesson__course=course).select_related(
            'enrollment__profile__user', 'block__lesson').order_by(
                *by_student_name('enrollment__profile__user__'), 'submitted'):
        works.append([safe_cell(logic.student_name(work.enrollment.profile.user)),
                      safe_cell(work.enrollment.profile.user.username), safe_cell(work.block.lesson.title),
                      safe_cell(work.block.title or ''),
                      timezone.localtime(work.submitted).strftime('%d.%m.%Y %H:%M'), work.get_status_display(),
                      work.grade if work.grade is not None else '',
                      '' if work.checked_by_ai else safe_cell(work.comment[:500])])
    for cell in works[1]:
        cell.font = Font(bold=True)
    buf = BytesIO()
    book.save(buf)
    response = HttpResponse(buf.getvalue(),
                            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename="course-%s.xlsx"' % course.key
    return response


def held_solutions(request, course):
    """Solutions of the course's problems held back by judge/utils/solution_checks.py, newest first."""
    problems = CourseBlock.objects.filter(lesson__course=course, type=CourseBlock.PROBLEM, problem__isnull=False) \
        .values('problem_id')
    learners = course_classes.visible_enrollments(course, request.user).values('profile_id')
    return SolutionCheck.objects.filter(level__gt=0, submission__problem_id__in=problems,
                                        submission__user_id__in=learners) \
        .select_related('submission__problem', 'submission__user__user', 'submission__source') \
        .order_by('-submission__date', '-id')


@login_required
def grading(request, key):
    course = get_led_course(request, key)
    show = request.GET.get('show')
    if show == 'code':
        page = Paginator(held_solutions(request, course), GRADE_PAGE).get_page(request.GET.get('page'))
        others = {(c.why or {}).get('similar_to') for c in page.object_list} - {None}
        names = {sub.id: logic.student_name(sub.user.user) for sub in Submission.objects.filter(
            id__in=[i for i in others if isinstance(i, int)]).select_related('user__user')}
        for check in page.object_list:
            check.reasons = solution_checks.reasons(check, names)
        return render(request, 'courses/grading.html', {
            'title': _('Проверка работ: %s') % course.title, 'course': course, 'page': page, 'show': show,
            'disabled': section_closed(), 'ai_available': course_grader.is_available(course),
            'can_edit': course.can_edit(request.user),
        })
    works = logic.latest_works().filter(block__lesson__course=course) \
        .select_related('enrollment__profile__user', 'block__lesson')
    if not course.sees_all_classes(request.user):
        works = works.filter(enrollment__in=course_classes.visible_enrollments(course, request.user))
    one = request.GET.get('work', '')
    if one.isdigit() and len(one) < 12:
        # One work opened from elsewhere (the teacher's list of handed-in projects).
        works, show = works.filter(id=int(one)), 'all'
    if show == 'suspect':
        works = works.filter(ai_level__gt=0, graded_by=None).order_by('-submitted', 'id')
    elif show == 'all':
        works = works.order_by('-submitted', 'id')
    else:
        works = works.filter(status=CourseWork.PENDING).order_by('submitted', 'id')
    page = Paginator(works, GRADE_PAGE).get_page(request.GET.get('page'))
    # Whose work a copied answer matches: one query for the page.
    others = {(w.signals or {}).get('similar_to') for w in page.object_list} - {None}
    names = {w.id: logic.student_name(w.enrollment.profile.user) for w in CourseWork.objects.filter(
        id__in=[i for i in others if isinstance(i, int)]).select_related('enrollment__profile__user')}
    for work in page.object_list:
        work.reasons = work_checks.reasons(work, names) if work.ai_level and work.graded_by_id is None else []
        work.project = projects.report(work) if projects.is_project(work.block) and \
            (work.signals or {}).get('project') else None
    hosted = course_hosting.infos(page.object_list)
    for work in page.object_list:
        work.hosted_info = hosted.get(work.id)
    return render(request, 'courses/grading.html', {
        'title': _('Проверка работ: %s') % course.title, 'course': course, 'page': page,
        'show': show if show in ('all', 'suspect') else 'new',
        'disabled': section_closed(), 'ai_available': course_grader.is_available(course),
        'ai_levels': work_checks.LABELS, 'can_edit': course.can_edit(request.user),
        'has_hosting': CourseBlock.objects.filter(lesson__course=course, type=CourseBlock.ASSIGNMENT,
                                                  data__contains={'mode': course_hosting.MODE}).exists(),
    })


@login_required
@require_POST
def grade(request, key, work_id):
    course = get_led_course(request, key)
    blocked = guard_write(request)
    if blocked:
        return blocked
    work = get_object_or_404(CourseWork.objects.select_related('enrollment__course', 'block'), id=work_id,
                             block__lesson__course=course,
                             enrollment__in=course_classes.visible_enrollments(course, request.user))
    later = CourseWork.objects.filter(enrollment=work.enrollment, block=work.block, id__gt=work.id).exists()
    if later:
        return message(request, _('Слушатель уже прислал новую версию.'), reverse('course_grading', args=[key]))
    back = request.POST.get('back')
    done = redirect(back if is_local(back) else reverse('course_grading', args=[key]))
    old_status, old_grade = work.status, work.grade
    if request.POST.get('result') == 'return':
        work.status, work.grade = CourseWork.RETURNED, None
    else:
        try:
            value = float(request.POST.get('grade', '').replace(',', '.'))
        except ValueError:
            return message(request, _('Укажите оценку числом.'), reverse('course_grading', args=[key]))
        work.status, work.grade = CourseWork.GRADED, max(0.0, min(value, logic.block_max(work.block)))
    work.comment = request.POST.get('comment', '').strip()[:5000]
    work.checked_by_ai = False
    work.ai_original_grade = None
    work.graded_by, work.graded_at = request.profile, timezone.now()
    work.save()
    grade_history.work_changed(work, old_status, old_grade, CourseGradeChange.TEACHER, request.profile)
    logic.refresh(work.enrollment)
    gradebook.keep_certificate_marks(work.enrollment)
    feedback.saved(request)
    return done


@login_required
@require_POST
def clear_solution(request, key, check_id):
    """A teacher counts a held-back solution toward the course after all, or holds it back again."""
    course = get_led_course(request, key)
    blocked = guard_write(request)
    if blocked:
        return blocked
    check = get_object_or_404(held_solutions(request, course), id=check_id)
    check.cleared = request.POST.get('result') != 'hold'
    check.cleared_by = request.profile if check.cleared else None
    check.save(update_fields=['cleared', 'cleared_by'])
    enrollment = CourseEnrollment.objects.filter(course=course, profile_id=check.submission.user_id) \
        .select_related('course', 'profile').first()
    if enrollment is not None:
        logic.refresh(enrollment)
        if not check.cleared:
            course_revoke.recheck(enrollment)
    feedback.saved(request)
    back = request.POST.get('back')
    return redirect(back if is_local(back) else reverse('course_grading', args=[key]) + '?show=code')


# ---------------------------------------------------------------- copy and delete

@login_required
@require_POST
def copy_course(request, key):
    course = get_course(request, key, edit=True)
    if not can_teach(request.user):
        return message(request, _('Создавать курсы могут только преподаватели.'),
                       reverse('course_catalog'), 403)
    blocked = guard_write(request)
    if blocked:
        return blocked
    with transaction.atomic():
        copy = Course.objects.get(id=course.id)
        copy.pk, copy.id = None, None
        copy.key, copy.author, copy.status = new_key(), request.profile, Course.DRAFT
        copy.title = (_('Копия: %s') % course.title)[:120]
        copy.enrollments_count, copy.is_hidden, copy.is_deleted = 0, False, False
        copy.invite_code = None
        # The dates of last year's enrolment must not close the copy.
        copy.options = {key: value for key, value in course.options.items() if not key.startswith('enroll_')}
        cover = clone_file(course.cover)
        copy.cover = ''
        if cover:
            copy.cover.save(cover.name, cover, save=False)
        copy.save()
        modules = {}
        for module in course.modules.all():
            old = module.id
            module.pk, module.id, module.course = None, None, copy
            module.save()
            modules[old] = module
        lessons = {}
        for lesson in CourseLesson.objects.filter(course=course):
            blocks = list(lesson.blocks.select_related('exam').prefetch_related('questions__options'))
            old_id = lesson.id
            lesson.pk, lesson.id, lesson.course = None, None, copy
            lesson.module = modules.get(lesson.module_id)
            lesson.save()
            lessons[old_id] = lesson
            for block in blocks:
                questions = list(block.questions.all())
                image, attached = clone_file(block.image), clone_file(block.file)
                block.pk, block.id, block.lesson = None, None, lesson
                block.image = block.file = ''
                if image:
                    block.image.save(image.name, image, save=False)
                if attached:
                    block.file.save(attached.name, attached, save=False)
                block.save()
                for question in questions:
                    options = list(question.options.all())
                    question.pk, question.id, question.block = None, None, block
                    question.save()
                    for option in options:
                        option.pk, option.id, option.question = None, None, question
                    CourseOption.objects.bulk_create(options)
        for material in CourseMaterial.objects.filter(course=course):
            attached = clone_file(material.file)
            material.pk, material.id, material.course = None, None, copy
            material.module = modules.get(material.module_id)
            material.lesson = lessons.get(material.lesson_id)
            material.file = ''
            if attached:
                material.file.save(attached.name, attached, save=False)
            material.save()
    feedback.saved(request, _('Копия создана'))
    return redirect('course_edit', key=copy.key)


@login_required
@require_POST
def delete_course(request, key):
    course = get_course(request, key)
    if not course.can_delete(request.user):
        raise Http404()
    blocked = guard_write(request)
    if blocked:
        return blocked
    Course.objects.filter(id=course.id).update(is_deleted=True)
    feedback.deleted(request)
    return redirect('course_my')
