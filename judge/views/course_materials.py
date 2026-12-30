"""Extra materials of a course: the teacher's page to manage them and the download for learners."""
import os

from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _

from judge.models import CourseLesson, CourseMaterial, CourseModule
from judge.utils import course_logic as logic, feedback
from judge.views.course import get_course, get_enrollment, guard_write, message, send_file
from judge.views.course_edit import FILE_EXT, FILE_MAX, EditError, new_order, number, renumber

# Pages are not accepted as files: they would run in the learner's browser when opened from disk.
MATERIAL_EXT = FILE_EXT - {'.html', '.htm', '.svg'}
MAX_PER_COURSE = 300
check_url = URLValidator(schemes=['http', 'https'])


def target(course, value):
    """(module, lesson) named by the form field `where`: course, module:<id> or lesson:<id>."""
    kind, _sep, number_ = (value or 'course').partition(':')
    if kind == 'course':
        return None, None
    if kind == 'module':
        return get_object_or_404(CourseModule, id=number(number_, 0, 10 ** 9, 0), course=course), None
    if kind == 'lesson':
        return None, get_object_or_404(CourseLesson, id=number(number_, 0, 10 ** 9, 0), course=course)
    raise Http404()


def siblings(material):
    return CourseMaterial.objects.filter(course=material.course_id, module=material.module_id,
                                         lesson=material.lesson_id)


def add(request, course):
    post = request.POST
    module, lesson = target(course, post.get('where'))
    kind = post.get('kind')
    if kind not in dict(CourseMaterial.KINDS):
        raise Http404()
    if course.materials.count() >= MAX_PER_COURSE:
        raise EditError(_('Слишком много материалов.'))
    material = CourseMaterial(course=course, module=module, lesson=lesson, kind=kind,
                              title=post.get('title', '').strip()[:200],
                              description=post.get('description', '').strip()[:2000])
    if kind in (CourseMaterial.LINK, CourseMaterial.VIDEO):
        material.url = post.get('url', '').strip()[:500]
        try:
            check_url(material.url)
        except ValidationError:
            raise EditError(_('Укажите ссылку, начинающуюся с http:// или https://'))
    upload = request.FILES.get('file') if kind == CourseMaterial.FILE else None
    if kind == CourseMaterial.FILE:
        if upload is None:
            raise EditError(_('Выберите файл.'))
        if os.path.splitext(upload.name)[1].lower() not in MATERIAL_EXT:
            raise EditError(_('Этот тип файла не принимается.'))
        if upload.size > FILE_MAX:
            raise EditError(_('Файл больше 25 МБ.'))
        material.file_name = os.path.basename(upload.name)[:120]
        material.file = upload
    material.title = material.title or material.file_name or material.url[:200]
    if not material.title:
        raise EditError(_('Назовите материал.'))
    material.order = new_order(siblings(material))
    material.save()


@login_required
def materials(request, key):
    course = get_course(request, key, edit=True)
    if request.method == 'POST':
        blocked = guard_write(request)
        if blocked:
            return blocked
        action = request.POST.get('action')
        try:
            if action == 'add':
                add(request, course)
                feedback.saved(request)
            else:
                material = get_object_or_404(CourseMaterial, id=number(request.POST.get('id'), 0, 10 ** 9, 0),
                                             course=course)
                if action == 'delete':
                    material.delete()
                    feedback.deleted(request)
                elif action in ('up', 'down'):
                    renumber(siblings(material), material.id, action)
                elif action == 'save':
                    material.title = request.POST.get('title', '').strip()[:200] or material.title
                    material.description = request.POST.get('description', '').strip()[:2000]
                    material.save(update_fields=['title', 'description'])
                    feedback.saved(request)
                else:
                    raise Http404()
        except EditError as error:
            return message(request, str(error), reverse('course_materials', args=[key]))
        return redirect('course_materials', key=key)
    lessons = logic.ordered_lessons(course, drafts=True)
    items = list(course.materials.select_related('module', 'lesson'))
    items.sort(key=lambda m: (m.lesson_id is not None, m.module_id is not None, m.module_id or 0,
                              m.lesson_id or 0, m.order, m.id))
    return render(request, 'courses/materials.html', {
        'title': _('Материалы: %s') % course.title, 'course': course, 'items': items, 'lessons': lessons,
        'modules': course.modules.all(), 'kinds': CourseMaterial.KINDS,
        'accept': ','.join(sorted(MATERIAL_EXT)),
    })


def visible_materials(course, lesson=None):
    """For the lesson page: the lesson's own and its module's; for the course page: the whole course's."""
    if lesson is None:
        return list(course.materials.filter(lesson=None).select_related('module')
                    .order_by('module__order', 'order', 'id'))
    items = list(course.materials.filter(lesson=lesson))
    if lesson.module_id:
        items += list(course.materials.filter(module=lesson.module_id, lesson=None))
    return items


@login_required
def material_file(request, key, material_id):
    course = get_course(request, key)
    material = get_object_or_404(CourseMaterial.objects.select_related('lesson'), id=material_id, course=course,
                                 kind=CourseMaterial.FILE)
    if not course.can_edit(request.user):
        enrollment = get_enrollment(request, course)
        if enrollment is None:
            raise Http404()
        if material.lesson_id and (material.lesson.is_draft or
                                   not logic.build_progress(enrollment).available.get(material.lesson_id)):
            raise Http404()
    return send_file(material.file, material.file_name)
