"""Course settings, one section at a time: saving a section never touches the fields of another one."""
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _, gettext_lazy

from judge.models import Course, CourseBlock, CourseLesson, CourseModule, Organization, Profile
from judge.utils import course_grader, course_logic as logic, course_rules, feedback, gradebook
from judge.utils import quiz_images as images
from judge.views.course import get_course, guard_write, message
from judge.views.course_edit import EditError, checked, number, store_image
from judge.views.course_journal import new_invite_code

SECTIONS = (
    ('general', gettext_lazy('Основное'), 'fa-info-circle'),
    ('access', gettext_lazy('Доступ'), 'fa-user-plus'),
    ('study', gettext_lazy('Прохождение'), 'fa-road'),
    ('grading', gettext_lazy('Оценки'), 'fa-star-o'),
    ('attempts', gettext_lazy('Тесты и сроки'), 'fa-repeat'),
    ('certificate', gettext_lazy('Сертификат'), 'fa-certificate'),
    ('team', gettext_lazy('Команда'), 'fa-users'),
)
MAX_COAUTHORS = 10
MAX_TEACHERS = 50
FROM_KIND = ('cert', 'min_mark', 'by_period')   # left to the kind of course unless the teacher chose
GRADING_KEYS = ('show', 'method', 'periods', 'round_from', 'hide')
CERTIFICATE_KEYS = ('cert', 'min_mark', 'by_period', 'need_lessons')
ACCESS_KEYS = ('enroll_open', 'enroll_from', 'enroll_until', 'enroll_pin', 'by_request', 'paid', 'price', 'seats')
STUDY_KEYS = ('comments', 'leave', 'show_count', 'announcement')


def may_manage_team(request, course):
    return course.is_owner(request.user) or Course.is_admin(request.user)


def merge_grading(course, kind, changes):
    """The stored grading settings with `changes` applied; the other section's values stay."""
    stored = course.grading if isinstance(course.grading, dict) else {}
    raw = {**stored, **changes}
    raw = {key: value for key, value in raw.items() if value not in (None, '')}
    cfg = gradebook.clean_config(raw, kind)
    return {key: value for key, value in cfg.items() if key not in FROM_KIND or key in raw}


# ---------------------------------------------------------------- one saver per section

def save_general(request, course):
    post = request.POST
    title = post.get('title', '').strip()[:120]
    if not title:
        raise EditError(_('Назовите курс.'))
    course.title = title
    # Required in the form; a request without it keeps the stored name (or the author's name), never an empty one.
    course.instructor_name = ' '.join(post.get('instructor_name', '').split())[:200] or logic.instructor_name(course)
    course.subject = post.get('subject', '').strip()[:60]
    course.description = post.get('description', '').strip()[:10000]
    if post.get('language') in dict(Course.LANGUAGES):
        course.language = post['language']
    if post.get('status') in (Course.DRAFT, Course.PUBLISHED):
        course.status = post['status']
    if post.get('remove_cover') and course.cover:
        images.delete_file(course.cover)
        course.cover = ''
    if request.FILES.get('cover'):
        store_image(course, 'cover', request.FILES['cover'])
    course.save(update_fields=['title', 'instructor_name', 'subject', 'description', 'language', 'status', 'cover',
                               'updated'])


def organization_for(request, course):
    pool = Organization.objects.all() if Course.is_admin(request.user) else request.profile.organizations.all()
    org = pool.filter(id=number(request.POST.get('organization'), 0, 10 ** 9, 0)).first()
    if org is None and 'organization' not in request.POST and course.organization_id:
        return course.organization  # a coauthor from elsewhere saves the course without moving it
    if org is None:
        raise EditError(_('Выберите организацию.'))
    return org


def save_access(request, course):
    post = request.POST
    if post.get('access') in dict(Course.ACCESS):
        course.access = post['access']
    course.organization = organization_for(request, course) if course.access == Course.ORG else None
    options = {key: value for key, value in course.options.items() if key not in ACCESS_KEYS}
    mode = post.get('enroll_mode') or ('open' if checked(request, 'enroll_open') else 'closed')
    if mode == 'closed':
        options['enroll_open'] = False
    elif mode == 'request':
        options['by_request'] = True
    if checked(request, 'paid'):
        options['paid'] = True
        cost = ' '.join(post.get('price', '').split())[:60]
        if cost:
            options['price'] = cost
    seats = number(post.get('seats'), 0, 100000, 0)
    if seats:
        options['seats'] = seats
    for key in ('enroll_from', 'enroll_until'):
        raw = post.get(key, '').strip()
        if raw:
            if course_rules.read_date(raw) is None:
                raise EditError(_('Неверная дата.'))
            options[key] = raw
    pin = course_rules.clean_pin(post.get('enroll_pin'))
    if pin:
        options['enroll_pin'] = pin
    course.options = options
    course.save(update_fields=['access', 'organization', 'options', 'updated'])


def save_study(request, course):
    course.sequential = checked(request, 'sequential')
    course.reviews_on = checked(request, 'reviews_on')
    options = {key: value for key, value in course.options.items() if key not in STUDY_KEYS}
    for key in ('comments', 'leave', 'show_count'):
        if not checked(request, key):
            options[key] = False
    text = request.POST.get('announcement', '').strip()[:1000]
    if text:
        options['announcement'] = text
    course.options = options
    course.save(update_fields=['sequential', 'reviews_on', 'options', 'updated'])


def posted_kinds(post, stored):
    """The course's own kinds of work from the form: the old ones keep their keys, new names get free keys."""
    kinds, used = [], set()
    for key, _title in stored:
        title = ' '.join(post.get('kind_' + key, '').split())[:40]
        if title:
            kinds.append([key, title])
            used.add(key)
    free = (key for key in ('u%d' % n for n in range(1, 100)) if key not in used and
            key not in {k for k, _t in stored})
    for n in range(2):
        title = ' '.join(post.get('kind_new%d' % n, '').split())[:40]
        if title:
            kinds.append([next(free), title])
    return kinds[:gradebook.MAX_KINDS]


def posted_parts(post):
    """Parts of a course on points from the form rows part_N_*; empty rows are left out."""
    parts = []
    for n in range(gradebook.MAX_PARTS + 1):
        prefix = 'part_%d_' % n
        if prefix + 'title' not in post:
            break
        items = []
        for m in range(gradebook.MAX_ITEMS + 1):
            row = '%sitem_%d_' % (prefix, m)
            if row + 'kind' not in post:
                break
            items.append({'kind': post.get(row + 'kind', ''), 'points': post.get(row + 'points', ''),
                          'how': post.get(row + 'how', 'avg')})
        parts.append({'title': post.get(prefix + 'title', ''), 'max': post.get(prefix + 'max', ''), 'items': items,
                      'closes': post.get(prefix + 'closes', ''), 'closed': post.get(prefix + 'closed') == 'on'})
    return parts


def save_grading(request, course):
    post = request.POST
    was_auto = course.auto_mode
    kind = post.get('kind', course.kind)
    if kind not in dict(Course.KINDS):
        kind = course.kind
    if kind != course.kind:
        # Another kind of course starts from that kind's own settings; the teacher changes them after.
        changes = {key: value for key, value in (course.grading or {}).items() if key == 'hide'}
        changes = {**{key: None for key in course.grading or {}}, **changes}
    else:
        changes = {key: post.get(key) for key in GRADING_KEYS}
        changes['thresholds'] = {mark: post.get('t' + mark) for mark in gradebook.THRESHOLDS}
        cfg = gradebook.config(course)
        changes['kinds'] = posted_kinds(post, cfg['kinds'])
        keys = [key for key, _title in CourseBlock.WORKS] + [key for key, _title in changes['kinds']]
        changes['weights'] = {work: post.get('w_' + work) for work in keys}
        if 'kinds_form' in post:
            changes['enabled'] = [key for key, _title in CourseBlock.WORKS if post.get('on_' + key) == 'on']
        if 'part_0_title' in post:
            changes['parts'] = posted_parts(post)
        changes['admit'] = post.get('admit', '')
        if post.get('show') == 'points' and not gradebook.clean_parts(changes.get('parts', [{}]), set(keys)) \
                and 'part_0_title' in post:
            raise EditError(_('Добавьте хотя бы одну часть.'))
    if kind and not course.kind:
        # With marks, handing something in must not give a five by itself.
        course.auto_mode = False
        changes['periods'] = changes.get('periods') if changes.get('periods') != '0' else ''
    else:
        course.auto_mode = checked(request, 'auto_mode')
    course.ai_check = checked(request, 'ai_check')
    # Counting work unchecked and having it checked exclude each other: a connected AI wins.
    if course.ai_check and course_grader.is_available(course):
        course.auto_mode = False
    course.grading = merge_grading(course, kind, changes)
    # The pass mark of a regular course is 60%; a subject passes by its marks.
    if kind and not course.kind and course.pass_percent == 60:
        course.pass_percent = 0
    elif course.kind and not kind and course.pass_percent == 0:
        course.pass_percent = 60
    course.kind = kind
    course.save(update_fields=['kind', 'grading', 'ai_check', 'auto_mode', 'pass_percent', 'updated'])
    if course.auto_mode and not was_auto:
        logic.autograde_pending(course)


def save_certificate(request, course):
    post = request.POST
    course.certificate = checked(request, 'certificate')
    course.pass_percent = number(post.get('pass_percent'), 0, 100, 0 if course.kind else 60)
    course.grading = merge_grading(course, course.kind, {key: post.get(key, '') for key in CERTIFICATE_KEYS})
    course.save(update_fields=['certificate', 'pass_percent', 'grading', 'updated'])


def save_attempts(request, course):
    course.options = course_rules.replaced(course.options, request.POST)
    course.save(update_fields=['options', 'updated'])


# ---------------------------------------------------------------- co-authors and teachers (the author or an admin)

def team_profile(request, course):
    if not may_manage_team(request, course):
        raise Http404()
    name = request.POST.get('login', '').strip()
    profile = Profile.objects.filter(user__username__iexact=name).first() if name else None
    if profile is None:
        raise EditError(_('Нет пользователя: %s') % name[:60])
    if profile.id == course.author_id:
        raise EditError(_('Это автор курса.'))
    return profile


def add_coauthor(request, course):
    profile = team_profile(request, course)
    if course.coauthors.count() >= MAX_COAUTHORS:
        raise EditError(_('Слишком много соавторов.'))
    course.teachers.remove(profile)
    course.coauthors.add(profile)


def remove_coauthor(request, course):
    if not may_manage_team(request, course):
        raise Http404()
    course.coauthors.remove(*course.coauthors.filter(id=number(request.POST.get('profile'), 0, 10 ** 9, 0)))


def add_teacher(request, course):
    """A teacher leads own classes of the course: their journal and works, not the lessons."""
    profile = team_profile(request, course)
    if course.coauthors.filter(id=profile.id).exists():
        raise EditError(_('Это соавтор курса.'))
    if course.teachers.count() >= MAX_TEACHERS:
        raise EditError(_('Слишком много преподавателей.'))
    course.teachers.add(profile)


def remove_teacher(request, course):
    if not may_manage_team(request, course):
        raise Http404()
    course.teachers.remove(*course.teachers.filter(id=number(request.POST.get('profile'), 0, 10 ** 9, 0)))


SAVERS = {
    'general': save_general, 'access': save_access, 'study': save_study, 'grading': save_grading,
    'attempts': save_attempts, 'certificate': save_certificate,
}


# ---------------------------------------------------------------- rules of modules and lessons

def posted_rules(post, prefix):
    return {key: post.get(prefix + key) for key in course_rules.KEYS}


def save_overrides(request, course):
    for model, letter in ((CourseModule, 'm'), (CourseLesson, 'l')):
        changed = []
        for row in model.objects.filter(course=course):
            prefix = '%s%d_' % (letter, row.id)
            if prefix + 'attempts' not in request.POST:
                continue   # not in the table that was sent (an empty module, a lesson added meanwhile)
            rules = course_rules.replaced(row.rules, posted_rules(request.POST, prefix))
            if rules != row.rules:
                row.rules = rules
                changed.append(row)
        model.objects.bulk_update(changed, ['rules'])


def reset_overrides(request, course):
    """Modules, lessons and test steps follow the course again. The pass mark a test came with stays unless the
    course sets one of its own: otherwise any answer would start to pass."""
    CourseModule.objects.filter(course=course).update(rules={})
    CourseLesson.objects.filter(course=course).update(rules={})
    keys = course_rules.STEP_KEYS
    if 'pass_percent' not in course_rules.own(course.options):
        keys = tuple(key for key in keys if key != 'pass_percent')
    changed = []
    for block in CourseBlock.objects.filter(lesson__course=course, type=CourseBlock.TEST):
        data = course_rules.replaced(block.data, {}, keys)
        if data != block.data:
            block.data = data
            changed.append(block)
    CourseBlock.objects.bulk_update(changed, ['data'])


def rule_cells(rules):
    """[(key, own value as a form value or '')] in the order of the table columns."""
    own = course_rules.own(rules)
    return [(key, int(own[key]) if key in own else '') for key in course_rules.KEYS]


def override_rows(course):
    """The program as table rows: modules, their lessons, and how many steps have values of their own."""
    steps = {}
    for lesson_id, data in CourseBlock.objects.filter(lesson__course=course, type=CourseBlock.TEST) \
            .values_list('lesson_id', 'data'):
        if course_rules.own(data, course_rules.STEP_KEYS):
            steps[lesson_id] = steps.get(lesson_id, 0) + 1
    rows, module_id = [], None
    for lesson in logic.ordered_lessons(course, drafts=True):
        if lesson.module_id and lesson.module_id != module_id:
            rows.append({'prefix': 'm%d_' % lesson.module_id, 'title': lesson.module.title, 'module': True,
                         'cells': rule_cells(lesson.module.rules)})
        module_id = lesson.module_id
        rows.append({'prefix': 'l%d_' % lesson.id, 'title': lesson.title, 'module': False, 'lesson': lesson,
                     'cells': rule_cells(lesson.rules), 'steps': steps.get(lesson.id, 0)})
    return rows


# ---------------------------------------------------------------- the page

HOWS = (('avg', gettext_lazy('среднее')), ('sum', gettext_lazy('по баллам шагов')), ('best', gettext_lazy('лучшая')),
        ('manual', gettext_lazy('вручную')))


def part_rows(cfg):
    """The parts of a course on points for the form, each with an empty row for a new kind, and an empty part."""
    def fmt(value):
        return gradebook.points_text(value) if value not in (None, '') else ''

    rows = []
    for part in cfg['parts'] + ([{'title': '', 'max': '', 'items': [], 'closes': '', 'closed': False}]
                                if len(cfg['parts']) < gradebook.MAX_PARTS else []):
        items = [dict(item, points=fmt(item['points'])) for item in part['items']]
        blank = 3 if not part['title'] else 1
        items += [{'kind': '', 'points': '', 'how': 'avg'}] * (blank if len(items) < gradebook.MAX_ITEMS else 0)
        rows.append(dict(part, max=fmt(part['max']), items=items))
    return rows


def context_for(request, course, section):
    data = {'title': _('Настройки курса'), 'course': course, 'section': section, 'sections': SECTIONS,
            'options': course.options}
    if section == 'general':
        data.update(languages=Course.LANGUAGES, instructor=logic.instructor_name(course))
    elif section == 'access':
        orgs = Organization.objects.all() if Course.is_admin(request.user) else request.profile.organizations.all()
        invite = request.build_absolute_uri(reverse('course_join', args=[course.invite_code])) \
            if course.invite_code else ''
        data.update(organizations=orgs, invite=invite,
                    link=request.build_absolute_uri(reverse('course_detail', args=[course.key])))
    elif section in ('grading', 'certificate'):
        cfg = gradebook.config(course)
        enabled = set(cfg['enabled'])
        data.update(cfg=cfg, kinds=Course.KINDS, chosen=course.grading if isinstance(course.grading, dict) else {},
                    works=[(work, str(label), '%g' % cfg['weights'].get(work, 1), work in enabled)
                           for work, label in CourseBlock.WORKS],
                    own_kinds=[(key, title, '%g' % cfg['weights'].get(key, 1)) for key, title in cfg['kinds']],
                    new_kinds=range(2) if len(cfg['kinds']) < gradebook.MAX_KINDS else range(0),
                    all_kinds=gradebook.kind_choices(cfg), part_rows=part_rows(cfg),
                    hows=HOWS, ai_available=course_grader.is_available(course))
    elif section == 'attempts':
        data.update(values=dict(rule_cells(course.options)), rows=override_rows(course))
    elif section == 'team':
        manage = may_manage_team(request, course)
        coauthors = list(course.coauthors.select_related('user').order_by('user__username'))
        leaders = list(course.teachers.select_related('user').order_by('user__username'))
        taken = [course.author_id] + [profile.id for profile in coauthors + leaders]
        teachers = Profile.objects.filter(is_teacher=True).exclude(id__in=taken).select_related('user') \
            .order_by('user__username')[:500] if manage else []
        data.update(author=course.author, coauthors=[(p, logic.full_name(p.user)) for p in coauthors],
                    leaders=[(p, logic.full_name(p.user)) for p in leaders],
                    author_name=logic.full_name(course.author.user), can_manage=manage,
                    teachers=[(p.user.username, logic.full_name(p.user)) for p in teachers])
    if section == 'general':
        data.update(can_delete=course.can_delete(request.user))
    return data


def handle_post(request, course, section):
    action = request.POST.get('action')
    if action == 'save' and section in SAVERS:
        SAVERS[section](request, course)
    elif action == 'coauthor_add':
        add_coauthor(request, course)
    elif action == 'coauthor_remove':
        remove_coauthor(request, course)
    elif action == 'teacher_add':
        add_teacher(request, course)
    elif action == 'teacher_remove':
        remove_teacher(request, course)
    elif action == 'overrides':
        save_overrides(request, course)
    elif action == 'reset':
        reset_overrides(request, course)
    elif action == 'invite_on':
        Course.objects.filter(id=course.id).update(invite_code=new_invite_code())
    elif action == 'invite_off':
        Course.objects.filter(id=course.id).update(invite_code=None)
    else:
        raise Http404()


@login_required
def settings_page(request, key):
    course = get_course(request, key, edit=True)
    codes = [code for code, _label, _icon in SECTIONS]
    if request.method == 'POST':
        blocked = guard_write(request)
        if blocked:
            return blocked
        section = request.POST.get('section', 'access')   # the invitation buttons live there
        if section not in codes:
            raise Http404()
        back = '%s?s=%s' % (reverse('course_system', args=[key]), section)
        try:
            with transaction.atomic():
                # Locked, so that two sections saved at the same time do not overwrite each other.
                handle_post(request, Course.objects.select_for_update().get(id=course.id), section)
        except EditError as error:
            return message(request, str(error), back)
        Course.objects.filter(id=course.id).update(updated=timezone.now())
        feedback.saved(request)
        return redirect(back)
    section = request.GET.get('s')
    section = section if section in codes else codes[0]
    return render(request, 'courses/system.html', context_for(request, course, section))
