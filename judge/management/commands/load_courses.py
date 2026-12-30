"""Add the ready-made courses (folders of the unpacked content and of scripts/content/courses/) to the site.

A course whose link key is not on the site yet is added. A course that is already there is left alone, unless the
folder holds a newer content version (META['version'] is greater than the version recorded in the misc config
item `course_version:<key>`): then the texts are refreshed in place. Modules, lessons, blocks and questions are
matched by position, so progress, attempts and works of learners stay attached. Course settings, and lessons or
blocks added by teachers, are never touched or removed. Runs after every deploy (scripts/deploy.sh).

A course folder holds course.py (META: key, title, subject, language, lang, version, description, ...) and files
m*.py, each defining MODULE = {'title': ..., 'lessons': [{'title', 'required', 'blocks': [...]}]}.
The shared helpers in ../_dsl.py are available in all of them. Block specs are dicts with a 'type': text, video,
test, assignment, problem, file (a 'path' under scripts/content/, copied to media), image, code (checked by
hidden tests), exam (a test in «Тесты», made closed: the teacher opens it there). A module may name its
'period' (quarter), a graded block its 'work' (kind of work); META may set 'kind', 'grading', 'auto_mode'.
"""
import os
import re

from django.conf import settings
from django.core.files import File
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand
from django.db import transaction

from judge.models import Course, CourseBlock, CourseLesson, CourseModule, CourseOption, CourseQuestion, MiscConfig, \
    Problem, Profile
from judge.models.course import youtube_id
from judge.utils import ai_pool, code_tests, course_exams
from judge.utils.course_logic import full_name
from judge.utils.option_order import block_orders

DEFAULT_DIR = os.path.join(settings.BASE_DIR, 'scripts', 'content', 'courses')
FILES_DIR = os.path.join(settings.BASE_DIR, 'scripts', 'content')   # sources of file blocks: textbooks/...


def private_dir(kind):
    return os.path.join(getattr(settings, 'OLYMP_CONTENT_PRIVATE', ''), kind)


def content_file(path):
    """The source of a file block: in the unpacked content (kind "files") or under scripts/content."""
    for root in (private_dir('files'), FILES_DIR):
        candidate = os.path.join(root, path)
        if os.path.isfile(candidate):
            return candidate
    return os.path.join(FILES_DIR, path)


MODULE_FILE = re.compile(r'm[0-9]+\.py')


class CourseContentError(Exception):
    pass


def read_folder(folder):
    """(META, [MODULE, ...]) from a course folder."""
    base = {}
    dsl = os.path.join(os.path.dirname(folder), '_dsl.py')
    if not os.path.isfile(dsl):
        dsl = os.path.join(DEFAULT_DIR, '_dsl.py')
    if os.path.isfile(dsl):
        with open(dsl, encoding='utf-8') as f:
            exec(compile(f.read(), '_dsl.py', 'exec'), base)
    scope = dict(base)
    with open(os.path.join(folder, 'course.py'), encoding='utf-8') as f:
        exec(compile(f.read(), 'course.py', 'exec'), scope)
    modules = []
    for name in sorted(os.listdir(folder)):
        if MODULE_FILE.fullmatch(name):
            part = dict(base)
            with open(os.path.join(folder, name), encoding='utf-8') as f:
                exec(compile(f.read(), name, 'exec'), part)
            modules.append(part['MODULE'])
    meta = scope['META']
    return meta, by_quarter(modules) if meta.get('modules_by_period') else modules


def by_quarter(modules):
    """A school course shows one module per quarter; the files keep the sections of the calendar plan."""
    names = ('', 'I четверть', 'II четверть', 'III четверть', 'IV четверть')
    result = {}
    for module in modules:
        period = module['period']
        row = result.setdefault(period, {'title': names[period], 'period': period, 'lessons': []})
        row['lessons'] = row['lessons'] + module['lessons']
    return [result[key] for key in sorted(result)]


def check_question(q, where):
    kind = q.get('type', CourseQuestion.SINGLE)
    options = q['options']
    answer = q['answer']
    if kind == CourseQuestion.SINGLE:
        if not isinstance(answer, int) or not 0 <= answer < len(options) or len(options) < 2:
            raise CourseContentError('%s: bad single question' % where)
    elif kind == CourseQuestion.MULTI:
        if not answer or any(not 0 <= a < len(options) for a in answer) or len(options) < 2:
            raise CourseContentError('%s: bad multi question' % where)
    elif kind in (CourseQuestion.NUMBER, CourseQuestion.TEXT):
        if not options:
            raise CourseContentError('%s: no accepted answers' % where)
    else:
        raise CourseContentError('%s: unknown type %s' % (where, kind))
    if not q['text'].strip():
        raise CourseContentError('%s: empty text' % where)


def question_text(q, lang='python'):
    """The question text; a code sample goes under it as a Markdown block."""
    if q.get('code'):
        return '%s\n\n```%s\n%s\n```' % (q['text'], lang, q['code'].rstrip('\n'))
    return q['text']


def test_orders(specs, lang):
    """New option orders for the questions of one test (see judge.utils.option_order)."""
    items = []
    for q in specs:
        answers = q['answer'] if isinstance(q['answer'], list) else [q['answer']]
        items.append((q.get('type', CourseQuestion.SINGLE), question_text(q, lang), [str(t) for t in q['options']],
                      set(answers)))
    return block_orders(items)


def option_rows(q, order):
    """(order, text, correct) of the options. Choices go in the test's mixed order, so the right one is not always
    first in the file's order; accepted answers of number and text questions keep their order."""
    kind = q.get('type', CourseQuestion.SINGLE)
    answers = q['answer'] if isinstance(q['answer'], list) else [q['answer']]
    rows = [(str(t), kind in (CourseQuestion.NUMBER, CourseQuestion.TEXT) or i in answers)
            for i, t in enumerate(q['options'])]
    if order:
        rows = [rows[i] for i in order]
    return [(n, t, correct) for n, (t, correct) in enumerate(rows)]


def validate(meta, modules):
    if not modules:
        raise CourseContentError('no modules')
    for mi, module in enumerate(modules, 1):
        for li, lesson in enumerate(module['lessons'], 1):
            if lesson.get('work') and lesson['work'] not in dict(CourseBlock.WORKS):
                raise CourseContentError('module %d lesson %d: unknown kind of work %s' % (mi, li, lesson['work']))
            for bi, block in enumerate(lesson['blocks'], 1):
                where = 'module %d lesson %d block %d' % (mi, li, bi)
                if block['type'] == 'video' and not youtube_id(block['video']):
                    raise CourseContentError('%s: bad video link' % where)
                if block['type'] == 'file' and not os.path.isfile(content_file(block['path'])):
                    raise CourseContentError('%s: no file %s' % (where, block['path']))
                if block.get('work') and block['work'] not in dict(CourseBlock.WORKS):
                    raise CourseContentError('%s: unknown kind of work %s' % (where, block['work']))
                if block['type'] == 'code':
                    try:
                        sources = [block['tests']] + [v['tests'] for v in block.get('variants', ()) if v.get('tests')]
                        for source in sources:
                            code_tests.test_list(source)
                    except code_tests.TestsBroken as e:
                        raise CourseContentError('%s: %s' % (where, e))
                if block['type'] == 'project':
                    try:
                        for topic in block['topics']:
                            if topic.get('tests'):
                                code_tests.test_list(topic['tests'])
                    except code_tests.TestsBroken as e:
                        raise CourseContentError('%s: %s' % (where, e))
                if block['type'] in ('test', 'exam'):
                    for qi, q in enumerate(block['questions'], 1):
                        check_question(q, '%s question %d' % (where, qi))
                        if q.get('level') and q['level'] not in course_exams.LEVELS:
                            raise CourseContentError('%s question %d: unknown level' % (where, qi))
                if block['type'] == 'exam':
                    for rule in course_exams.loader_rules(block):
                        found = [q for q in block['questions'] if (not rule[0] or q.get('topic') == rule[0]) and
                                 (not rule[1] or q.get('level') == rule[1])]
                        if len(found) < rule[2]:
                            raise CourseContentError('%s: %d questions wanted, %d found' % (where, rule[2], len(found)))


def block_type(kind):
    """The block type of a spec: code checked by tests is an assignment of its own mode."""
    return CourseBlock.ASSIGNMENT if kind in ('code', 'project') else kind


def stored_file(path):
    """The media name of a file shipped with the content; copied there once."""
    if not default_storage.exists(path):
        with open(content_file(path), 'rb') as handle:
            default_storage.save(path, File(handle))
    return path


def version_key(key):
    return 'course_version:%s' % key


def stored_version(key):
    value = MiscConfig.objects.filter(key=version_key(key)).values_list('value', flat=True).first()
    return int(value) if value and value.isdigit() else None


def store_version(key, version):
    MiscConfig.objects.update_or_create(key=version_key(key), defaults={'value': str(version)})


class Command(BaseCommand):
    help = 'Add the ready-made courses (only those not on the site yet) and refresh them when the content is newer.'

    def add_arguments(self, parser):
        parser.add_argument('--dir', help='one folder of courses (default: the unpacked content and %s)' %
                            DEFAULT_DIR)
        parser.add_argument('--author', default='', help="the site's owner by default")
        parser.add_argument('--only', default='', help='folder name of one course')

    def handle(self, *args, **options):
        roots = [options['dir']] if options['dir'] else [private_dir('courses'), DEFAULT_DIR]
        folders = {}
        for root in roots:
            if os.path.isdir(root):
                for name in os.listdir(root):
                    if os.path.isfile(os.path.join(root, name, 'course.py')):
                        folders.setdefault(name, os.path.join(root, name))
        if not folders:
            self.stdout.write('Courses: none in %s' % ', '.join(roots))
            return
        name = options['author'] or next(iter(ai_pool.site_owner_names()), '')
        author = Profile.objects.filter(user__username=name).first() if name else None
        if author is None:
            self.stdout.write('Courses: no user %s, skipped' % (name or '-'))
            return
        for name in sorted(folders):
            folder = folders[name]
            if options['only'] and options['only'] != name:
                continue
            meta, modules = read_folder(folder)
            validate(meta, modules)
            version = meta.get('version', 1)
            course = Course.objects.filter(key=meta['key']).first()
            if course is None:
                with transaction.atomic():
                    self.create(author, meta, modules)
                    store_version(meta['key'], version)
                self.stdout.write('Courses: added %s' % meta['key'])
            elif (stored_version(meta['key']) or 1) < version:
                with transaction.atomic():
                    changed = self.refresh(course, meta, modules)
                    store_version(meta['key'], version)
                self.stdout.write('Courses: %s refreshed to version %d (%d items)' % (meta['key'], version, changed))
            else:
                self.stdout.write('Courses: %s is already on the site' % meta['key'])

    # ------------------------------------------------------------ create

    def create(self, author, meta, modules):
        if not author.is_teacher:
            Profile.objects.filter(id=author.id).update(is_teacher=True)
        course = Course.objects.create(
            author=author, key=meta['key'], title=meta['title'],
            instructor_name=meta.get('instructor') or full_name(author.user),
            subject=meta.get('subject', ''),
            language=meta.get('language', 'ru'), description=meta.get('description', ''), access=Course.PUBLIC,
            status=Course.PUBLISHED, sequential=meta.get('sequential', False),
            pass_percent=meta.get('pass_percent', 0 if meta.get('kind') else 60), certificate=True, reviews_on=True,
            auto_mode=meta.get('auto_mode', True), kind=meta.get('kind', ''), grading=meta.get('grading', {}),
            ai_check=meta.get('ai_check', True))
        lang = meta.get('lang', 'python')
        for mi, module in enumerate(modules):
            row = CourseModule.objects.create(course=course, title=module['title'], order=mi)
            for li, lesson in enumerate(module['lessons']):
                item = CourseLesson.objects.create(
                    course=course, module=row, order=li, title=lesson['title'],
                    period=lesson.get('period', module.get('period', 0)), work=lesson.get('work', ''),
                    is_required=lesson.get('required', True), mark_required=lesson.get('mark', True))
                for bi, block in enumerate(lesson['blocks']):
                    self.add_block(item, bi, block, lang)

    def block_fields(self, spec, lang):
        kind = spec['type']
        fields = {'title': spec.get('title', ''), 'text': spec.get('text', ''), 'work': spec.get('work', ''),
                  'points': spec.get('points', 10), 'data': spec.get('data', {})}
        if kind == 'video':
            fields['youtube_id'] = youtube_id(spec['video'])
        elif kind == 'problem':
            fields['data'] = {'pass_percent': spec.get('pass_percent', 100)}
        elif kind == 'exam':
            fields['data'] = {'pass_percent': spec.get('pass_percent', 0)}
        elif kind == 'project':
            fields['data'] = {'mode': 'project', 'allow_text': False, 'allow_file': True, 'pass_percent': 0,
                              'topics': [{key: t.get(key, '') for key in ('title', 'text', 'tests')}
                                         for t in spec['topics']],
                              'criteria': list(spec.get('criteria', ())), 'parts': spec.get('parts', {}),
                              'per_group': spec.get('per_group', 0), 'attempts': spec.get('attempts', 3)}
        elif kind == 'test':
            # Only what the content really sets: the rest follows the settings of the course.
            fields['data'] = {'pass_percent': spec.get('pass_percent', 60)}
            fields['data'].update({key: spec[key] for key in ('attempts', 'shuffle') if spec.get(key)})
        elif kind == 'assignment':
            accept = spec.get('accept') or (['text', 'file'] if spec.get('file', True) else ['text'])
            fields['data'] = {'allow_text': 'text' in accept or 'code' in accept, 'allow_file': 'file' in accept,
                              'pass_percent': 0, 'code_answer': 'code' in accept,
                              'criteria': list(spec.get('criteria', ())),
                              'variants': [{key: v.get(key, '') for key in ('title', 'text')}
                                           for v in spec.get('variants', ())]}
        elif kind == 'code':
            fields['data'] = {'mode': 'code', 'allow_text': True, 'allow_file': False, 'pass_percent': 0,
                              'starter': spec.get('starter', ''), 'tests': spec['tests'],
                              'attempts': spec.get('attempts', code_tests.DEFAULT_ATTEMPTS),
                              'variants': [{key: v.get(key, '') for key in ('title', 'text', 'starter', 'tests')}
                                           for v in spec.get('variants', ())]}
        return fields

    def add_block(self, lesson, order, spec, lang):
        kind = spec['type']
        fields = self.block_fields(spec, lang)
        block = CourseBlock(lesson=lesson, order=order, type=block_type(kind),
                            is_required=spec.get('required', kind in ('test', 'code', 'exam', 'project')), **fields)
        if kind == 'problem':
            problem = Problem.objects.filter(code=spec['code'], is_public=True).first()
            if problem is None:
                self.stdout.write('Courses: problem %s is not public here, block skipped' % spec['code'])
                return
            block.problem = problem
            block.title = block.title or problem.name
        if kind == 'file':
            block.file.name = stored_file(spec['path'])
        block.save()
        if kind == 'test':
            orders = test_orders(spec['questions'], lang)
            for qi, q in enumerate(spec['questions']):
                self.add_question(block, qi, q, lang, orders[qi])
        if kind == 'exam':
            course_exams.load_exam(block, spec, lesson.course.author, lang)

    def add_question(self, block, order, q, lang, option_order):
        kind = q.get('type', CourseQuestion.SINGLE)
        question = CourseQuestion.objects.create(
            block=block, order=order, type=kind, text=question_text(q, lang), explanation=q.get('expl', ''),
            points=q.get('points', 1))
        self.add_options(question, q, option_order)

    def add_options(self, question, q, option_order):
        rows = [CourseOption(question=question, order=order, text=text, is_correct=correct)
                for order, text, correct in option_rows(q, option_order)]
        CourseOption.objects.bulk_create(rows)

    # ------------------------------------------------------------ refresh

    def refresh(self, course, meta, modules):
        """Update texts in place by position. Returns the number of changed items."""
        lang = meta.get('lang', 'python')
        changed = 0
        if meta.get('description') and course.description != meta['description']:
            course.description = meta['description']
            course.save(update_fields=['description'])
            changed += 1
        rows = list(course.modules.order_by('order', 'id'))
        for mi, module in enumerate(modules):
            row = rows[mi] if mi < len(rows) else None
            if row is None:
                row = CourseModule.objects.create(course=course, title=module['title'], order=mi)
                rows.append(row)
                changed += 1
            elif row.title != module['title']:
                row.title = module['title']
                row.save(update_fields=['title'])
                changed += 1
            lessons = list(row.lessons.order_by('order', 'id'))
            for li, lesson in enumerate(module['lessons']):
                item = lessons[li] if li < len(lessons) else None
                if item is None:
                    item = CourseLesson.objects.create(
                        course=course, module=row, order=li, title=lesson['title'],
                        period=lesson.get('period', module.get('period', 0)), work=lesson.get('work', ''),
                        is_required=lesson.get('required', True), mark_required=lesson.get('mark', True))
                    lessons.append(item)
                    changed += 1
                else:
                    wanted = (lesson['title'], lesson.get('period') or module.get('period') or item.period,
                              lesson.get('work') or item.work)
                    if (item.title, item.period, item.work) != wanted:
                        item.title, item.period, item.work = wanted
                        item.save(update_fields=['title', 'period', 'work'])
                        changed += 1
                changed += self.refresh_blocks(item, lesson['blocks'], lang)
        return changed

    def refresh_blocks(self, lesson, specs, lang):
        changed = 0
        blocks = list(lesson.blocks.order_by('order', 'id'))
        for bi, spec in enumerate(specs):
            block = blocks[bi] if bi < len(blocks) else None
            if block is None:
                self.add_block(lesson, bi, spec, lang)
                changed += 1
                continue
            if block.type != block_type(spec['type']):
                continue  # a teacher put another kind of block here: leave it
            fields = self.block_fields(spec, lang)
            keep = {'text': fields['text'], 'title': fields['title']}
            if fields['work']:
                keep['work'] = fields['work']
            if block.type == 'video':
                keep['youtube_id'] = fields['youtube_id']
            if spec['type'] == 'code':
                keep['data'] = dict(block.data or {}, **{k: fields['data'][k] for k in
                                                         ('mode', 'starter', 'tests', 'variants', 'attempts')})
            if spec['type'] == 'assignment' and {'criteria', 'variants', 'accept'} & set(spec):
                keep['data'] = dict(block.data or {}, **{k: fields['data'][k] for k in
                                                         ('criteria', 'variants', 'code_answer', 'allow_text',
                                                          'allow_file')})
            if spec['type'] == 'project':
                keep['data'] = dict(block.data or {}, **{k: fields['data'][k] for k in
                                                         ('mode', 'topics', 'criteria', 'parts', 'per_group',
                                                          'attempts')})
            if block.type == 'problem':
                keep.pop('title')
                changed += self.refresh_problem(block, spec)
            if any(getattr(block, k) != v for k, v in keep.items()):
                for k, v in keep.items():
                    setattr(block, k, v)
                block.save()
                changed += 1
            if block.type == 'test':
                changed += self.refresh_questions(block, spec['questions'], lang)
            if block.type == 'exam':
                changed += course_exams.load_exam(block, spec, lesson.course.author, lang)
        return changed

    def refresh_problem(self, block, spec):
        """Point the block at the problem the content names now; a title equal to the old problem's name follows."""
        if block.problem_id and block.problem.code == spec['code']:
            return 0
        problem = Problem.objects.filter(code=spec['code'], is_public=True).first()
        if problem is None:
            self.stdout.write('Courses: problem %s is not public here, block left as it was' % spec['code'])
            return 0
        if not block.title or (block.problem_id and block.title == block.problem.name):
            block.title = problem.name
        block.problem = problem
        block.save(update_fields=['problem', 'title'])
        return 1

    def same_question(self, question, q, lang, option_order):
        kind = q.get('type', CourseQuestion.SINGLE)
        wanted = option_rows(q, option_order)
        have = list(question.options.order_by('order', 'id').values_list('order', 'text', 'is_correct'))
        same = (question.type, question.text, question.explanation, question.points) == \
            (kind, question_text(q, lang), q.get('expl', ''), q.get('points', 1))
        return same and have == wanted

    def refresh_questions(self, block, specs, lang):
        changed = 0
        questions = list(block.questions.order_by('order', 'id'))
        orders = test_orders(specs, lang)
        for qi, q in enumerate(specs):
            question = questions[qi] if qi < len(questions) else None
            if question is None:
                self.add_question(block, qi, q, lang, orders[qi])
                changed += 1
                continue
            if self.same_question(question, q, lang, orders[qi]):
                continue  # unchanged: keep the options, so earlier attempts still point at them
            question.type = q.get('type', CourseQuestion.SINGLE)
            question.text = question_text(q, lang)
            question.explanation = q.get('expl', '')
            question.points = q.get('points', 1)
            question.save()
            question.options.all().delete()
            self.add_options(question, q, orders[qi])
            changed += 1
        return changed
