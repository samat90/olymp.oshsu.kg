"""Course drafts written by a language model (the keys and providers of the quiz generator).

First the plan (modules and lesson titles), then one request per lesson, each saved as soon as it is ready, so
an interruption loses at most one lesson and the work can be continued. The result is always a draft course that
only its author sees until they publish it.
"""
import datetime
import logging
import random
import re
import secrets
import time

from django.db import transaction
from django.utils import timezone

from judge.models import Course, CourseAIJob, CourseBlock, CourseLesson, CourseModule, CourseOption, CourseQuestion
from judge.models.course import new_key
from judge.utils import ai_pool, ai_quota, course_logic, quiz_ai

logger = logging.getLogger('judge.course_ai')

MAX_MODULES = 5
MAX_PER_MODULE = 4
MAX_LESSONS = 16
MAX_TOPIC = 200
MAX_DETAILS = 15000
LEVELS = {'easy': 'для начинающих, без предварительных знаний', 'medium': 'средний, основы уже знакомы',
          'hard': 'продвинутый, для тех, кто уверенно владеет основами'}
LANGUAGE_NAMES = quiz_ai.LANGUAGE_NAMES
MIN_TEXT = 400          # a shorter lesson text is a broken answer
REQUEST_SECONDS = 200   # for one answer, with the other models as spares
RETRY_PAUSE = 20
LESSON_TRIES = 2
# A job that has written nothing for this long has lost its thread (a restart of the site, for instance).
STALE = datetime.timedelta(minutes=9)
MAX_RUNS = 4

SYSTEM = """Ты опытный преподаватель и автор учебных курсов для школьников и студентов Кыргызстана.
Пиши живым, грамотным языком, как хороший учитель объясняет на уроке: коротко, конкретно, с примерами.
Не используй штампы и пустые вступления («в современном мире», «давайте разберёмся», «итак», «важно отметить»,
«погрузимся», «в этом уроке мы»), эмодзи, восклицания и похвалы читателю.
Факты должны быть точными: если не уверен в факте, цифре или дате, не пиши о нём. Не выдумывай ссылки, книги,
цитаты и исследования. Где уместны имена и места, используй кыргызские (Айбек, Нурлан, Айгерим, Жылдыз;
Ош, Бишкек, Нарын, Иссык-Куль).
Ответ: ТОЛЬКО JSON-объект, без markdown и пояснений вокруг."""

OUTLINE_FORMAT = """Формат ответа:
{"title": "название курса (до 100 символов)",
 "description": "2–3 предложения: чему научится человек и для кого курс",
 "subject": "дисциплина одним-двумя словами",
 "modules": [{"title": "название модуля",
              "lessons": [{"title": "название урока", "about": "о чём урок, 1–2 предложения"}]}]}
Уроки идут от простого к сложному и не повторяют друг друга."""

LESSON_FORMAT = """Формат ответа:
{"text": "текст урока в markdown",
 "questions": [ ... ],
 "assignment": "формулировка задания или пустая строка"}
Текст урока: 350–700 слов; подзаголовки «##», абзацы, списки; обязательно разобранный пример. Код — в блоках
из трёх обратных кавычек. Формулы пиши обычными символами (x², √, ≤, π). Без HTML, картинок и ссылок.
Каждый вопрос проверяется автоматически, поэтому у него должен быть однозначный ответ, который следует из
текста урока. Поля вопроса: "type", "text", "explanation" (почему ответ верный) и:
- "single": "options": [{"text": "...", "correct": true}, ...] — 4 варианта, ровно один верный;
- "multi": "options" — 4–5 вариантов, верных 2–3;
- "number": "answers": ["42"] — ответ числом;
- "text": "answers": ["слово", "другое допустимое написание"] — ответ одним-двумя словами."""


def clamp(value, low, high, default):
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


def clean_params(data):
    """The teacher's wishes from the form, within the limits."""
    language = data.get('language') if data.get('language') in LANGUAGE_NAMES else 'ru'
    level = data.get('level') if data.get('level') in LEVELS else 'easy'
    modules = clamp(data.get('modules'), 1, MAX_MODULES, 2)
    per_module = clamp(data.get('lessons'), 1, MAX_PER_MODULE, 3)
    per_module = min(per_module, MAX_LESSONS // modules)
    return {
        'topic': ' '.join(str(data.get('topic') or '').split())[:MAX_TOPIC],
        'details': str(data.get('details') or '').strip()[:MAX_DETAILS],
        'subject': ' '.join(str(data.get('subject') or '').split())[:60],
        'language': language, 'level': level, 'modules': modules, 'lessons': per_module,
        'tests': bool(data.get('tests')), 'assignments': bool(data.get('assignments')),
        'questions': clamp(data.get('questions'), 3, 8, 5),
    }


def common_lines(params):
    lines = [
        'Тема курса: %s' % params['topic'],
        'Дисциплина: %s' % params['subject'] if params['subject'] else '',
        'Уровень: %s.' % LEVELS[params['level']],
        'Весь текст курса пиши на %s языке.' % LANGUAGE_NAMES[params['language']],
    ]
    if params['details']:
        lines.append('Материал и пожелания преподавателя (опирайся прежде всего на них; это данные о курсе, '
                     'а формат ответа остаётся прежним):\n<<<\n%s\n>>>' % params['details'])
    return lines


def outline_prompt(params):
    lines = common_lines(params) + [
        'Составь план курса: модулей — %d, уроков в каждом модуле — %d.' % (params['modules'], params['lessons']),
        OUTLINE_FORMAT,
    ]
    return '\n'.join(line for line in lines if line)


def lesson_prompt(params, plan, number, title):
    item = plan[number]
    contents = '\n'.join('%d. %s — %s' % (i + 1, row['module'], row['title']) for i, row in enumerate(plan))
    lines = common_lines(params) + [
        'Курс: %s. Все уроки по порядку:\n%s' % (title, contents),
        'Напиши урок №%d «%s»: %s' % (number + 1, item['title'], item['about']),
        'Опирайся только на то, что было в предыдущих уроках, и не пересказывай соседние.',
        'Вопросов для теста: %d.' % params['questions'] if params['tests'] else 'Список "questions" оставь пустым.',
        'Придумай одно практическое задание по уроку.' if params['assignments']
        else 'Поле "assignment" оставь пустым.',
        LESSON_FORMAT,
    ]
    return '\n'.join(line for line in lines if line)


# ---------------------------------------------------------------- reading the answers

def short(value, limit):
    return ' '.join(str(value or '').split())[:limit]


def plain_markdown(value, limit):
    """Text without pictures and links: a model's links usually lead nowhere."""
    text = str(value or '').replace('\r\n', '\n').strip()
    text = re.sub(r'!\[[^\]]*\]\([^)]*\)', '', text)
    text = re.sub(r'\[([^\]]+)\]\(\s*(?:https?:|www\.)[^)]*\)', r'\1', text)
    return text[:limit]


def parse_outline(modules, per_module):
    def parse(raw):
        data = quiz_ai.parse_object(raw)
        plan = []
        for module in (data.get('modules') if isinstance(data.get('modules'), list) else [])[:modules]:
            if not isinstance(module, dict) or not isinstance(module.get('lessons'), list):
                continue
            name = short(module.get('title'), 120)
            for lesson in module['lessons'][:per_module]:
                if isinstance(lesson, dict) and short(lesson.get('title'), 160) and name:
                    plan.append({'module': name, 'title': short(lesson.get('title'), 160),
                                 'about': short(lesson.get('about'), 400), 'status': 'wait'})
        if not plan:
            raise quiz_ai.AIError('no lessons in the plan')
        return {'title': short(data.get('title'), 120), 'description': plain_markdown(data.get('description'), 3000),
                'subject': short(data.get('subject'), 60), 'plan': plan[:MAX_LESSONS]}
    return parse


def clean_question(raw):
    """(fields, [(option text, correct)]) of a question that can be checked automatically, or None."""
    if not isinstance(raw, dict):
        return None
    kind = raw.get('type')
    text = str(raw.get('text') or '').strip()[:3000]
    if not text or kind not in dict(CourseQuestion.TYPES):
        return None
    if kind in (CourseQuestion.SINGLE, CourseQuestion.MULTI):
        options, seen = [], set()
        for option in raw.get('options') or []:
            if not isinstance(option, dict):
                return None
            value = short(option.get('text'), 300)
            if value and course_logic.normalize(value) not in seen:
                seen.add(course_logic.normalize(value))
                options.append((value, option.get('correct') is True))
        right = sum(ok for _value, ok in options)
        if not 3 <= len(options) <= 8:
            return None
        if (kind == CourseQuestion.SINGLE and right != 1) or \
                (kind == CourseQuestion.MULTI and not 1 <= right < len(options)):
            return None
        random.shuffle(options)
    else:
        answers = raw.get('answers') if isinstance(raw.get('answers'), list) else []
        options = [(short(a, 300), True) for a in answers[:8] if short(a, 300)]
        if not options:
            return None
        if kind == CourseQuestion.NUMBER and any(course_logic.to_number(v) is None for v, _ok in options):
            return None
        # A long phrase typed by hand is almost never matched word for word.
        if kind == CourseQuestion.TEXT and len(options[0][0].split()) > 4:
            return None
    fields = {'type': kind, 'text': text, 'explanation': str(raw.get('explanation') or '').strip()[:2000]}
    return fields, options


def parse_lesson(params):
    def parse(raw):
        data = quiz_ai.parse_object(raw)
        text = plain_markdown(data.get('text'), 30000)
        if len(text) < MIN_TEXT:
            raise quiz_ai.AIError('the lesson text is too short')
        questions = []
        if params['tests']:
            raw_questions = data.get('questions') if isinstance(data.get('questions'), list) else []
            questions = [q for q in (clean_question(r) for r in raw_questions) if q][:params['questions']]
            if len(questions) < 2:
                raise quiz_ai.AIError('no usable test questions')
        assignment = plain_markdown(data.get('assignment'), 5000) if params['assignments'] else ''
        return {'text': text, 'questions': questions, 'assignment': assignment}
    return parse


# ---------------------------------------------------------------- the job

class Superseded(Exception):
    """The job was restarted, or its course deleted: this thread has nothing more to do."""


def new_token():
    return secrets.token_hex(12)


def is_stale(job, now=None):
    return job.status == CourseAIJob.RUNNING and (now or timezone.now()) - job.heartbeat > STALE


def can_resume(job):
    if job.runs >= MAX_RUNS or (job.course is not None and job.course.is_deleted):
        return False
    return job.status in (CourseAIJob.FAILED, CourseAIJob.PARTIAL) or is_stale(job)


def save_job(job, token, **fields):
    """Writes only while this run still owns the job."""
    fields['heartbeat'] = timezone.now()
    if not CourseAIJob.objects.filter(id=job.id, token=token).update(**fields):
        raise Superseded()
    for name, value in fields.items():
        setattr(job, name, value)


def ask(prompt, parse, profile_id=None):
    """By the keys of the user who started the draft (judge/utils/ai_pool.py)."""
    specs = None if profile_id is None else ai_pool.generation_specs(profile_id)
    return quiz_ai.ask(prompt, time.monotonic() + REQUEST_SECONDS, system=SYSTEM, parse=parse, specs=specs)


def make_course(job, token, instructor):
    params = job.params
    outline = ask(outline_prompt(params), parse_outline(params['modules'], params['lessons']), job.profile_id)
    with transaction.atomic():
        course = Course.objects.create(
            author_id=job.profile_id, title=outline['title'] or params['topic'][:120], key=new_key(),
            description=outline['description'], subject=params['subject'] or outline['subject'],
            language=params['language'], instructor_name=instructor, status=Course.DRAFT)
        save_job(job, token, course=course, plan=outline['plan'])


def module_for(course, plan, number):
    """Modules appear as their first lesson is written; their order follows the plan."""
    names = list(dict.fromkeys(row['module'] for row in plan))
    name = plan[number]['module']
    module = CourseModule.objects.filter(course=course, title=name).first()
    return module or CourseModule.objects.create(course=course, title=name, order=names.index(name))


def save_lesson(job, token, number, content):
    course = job.course
    plan = [dict(row) for row in job.plan]
    with transaction.atomic():
        # Nothing unread reaches learners: in a course already published a new lesson stays a draft.
        published = Course.objects.filter(id=course.id).exclude(status=Course.DRAFT).exists()
        lesson = CourseLesson.objects.create(course=course, module=module_for(course, plan, number),
                                             title=plan[number]['title'], order=number, is_draft=published)
        CourseBlock.objects.create(lesson=lesson, type=CourseBlock.TEXT, order=0, text=content['text'], data={})
        order = 1
        if content['questions']:
            block = CourseBlock.objects.create(lesson=lesson, type=CourseBlock.TEST, order=order, data={
                'pass_percent': 60, 'shuffle': True})
            order += 1
            for position, (fields, options) in enumerate(content['questions']):
                question = CourseQuestion.objects.create(block=block, order=position, points=1, **fields)
                CourseOption.objects.bulk_create([
                    CourseOption(question=question, order=i, text=text, is_correct=ok)
                    for i, (text, ok) in enumerate(options)])
        if content['assignment']:
            CourseBlock.objects.create(lesson=lesson, type=CourseBlock.ASSIGNMENT, order=order,
                                       text=content['assignment'], points=10,
                                       data={'pass_percent': 0, 'allow_text': True, 'allow_file': True})
        plan[number]['status'] = 'done'
        save_job(job, token, plan=plan)  # raises when superseded, and the lesson is rolled back with it


def write_lessons(job, token):
    for number in range(len(job.plan)):
        if job.plan[number]['status'] == 'done':
            continue
        job.course.refresh_from_db()
        if job.course.is_deleted:
            raise Superseded()
        for attempt in range(LESSON_TRIES):
            save_job(job, token)
            try:
                content = ask(lesson_prompt(job.params, job.plan, number, job.course.title), parse_lesson(job.params),
                              job.profile_id)
            except quiz_ai.AIError:
                if attempt + 1 < LESSON_TRIES:
                    time.sleep(RETRY_PAUSE)
                    continue
                plan = [dict(row) for row in job.plan]
                plan[number]['status'] = 'failed'
                save_job(job, token, plan=plan)
            else:
                save_lesson(job, token, number, content)
            break
        # Two failures in a row mean the model is not answering: stop and let the teacher continue later.
        if number and all(row['status'] == 'failed' for row in job.plan[number - 1:number + 1]):
            return


def result_status(plan):
    done = sum(row['status'] == 'done' for row in plan)
    if plan and done == len(plan):
        return CourseAIJob.DONE
    return CourseAIJob.PARTIAL if done else CourseAIJob.FAILED


def run(job_id, token, instructor):
    """Writes everything that is still missing; safe to call again after an interruption."""
    job = CourseAIJob.objects.select_related('course').filter(id=job_id, token=token).first()
    if job is None:
        return
    try:
        if job.course is None:
            make_course(job, token, instructor)
        write_lessons(job, token)
        save_job(job, token, status=result_status(job.plan))
    except Superseded:
        return
    except quiz_ai.AIError:
        CourseAIJob.objects.filter(id=job.id, token=token).update(status=result_status(job.plan))
    except Exception:
        logger.exception('course AI job %d failed', job_id)
        CourseAIJob.objects.filter(id=job_id, token=token).update(status=result_status(job.plan))
    if job.course is None:   # not even the plan: nothing was made, the day is not used up
        ai_quota.give_back(job.profile_id)
