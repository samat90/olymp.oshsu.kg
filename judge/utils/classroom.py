"""What students did of a homework, and the journal of a class.

Everything is read from the work itself (submissions, card tests, ORT attempts, lesson progress), with one
query per task for the whole class.
"""
from dataclasses import dataclass

from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _

from judge.models import Course, CourseProgress, DeckResult, HomeworkItem, HomeworkMark, OrtAttempt, Submission
from judge.utils import ort
from judge.utils.cards import TEST_SIZE
from judge.utils.course_logic import full_name
from judge.utils.excel import safe_cell  # noqa: F401

ORT_MIN_QUESTIONS = 5
DEFAULT_TARGETS = {HomeworkItem.PROBLEM: 100, HomeworkItem.DECK: 80, HomeworkItem.ORT: 70,
                   HomeworkItem.LESSON: 100, HomeworkItem.EXAM: 50}


@dataclass
class Result:
    ratio: float = 0.0
    done_at: object = None

    @property
    def done(self):
        return self.done_at is not None

    @property
    def percent(self):
        return int(100 * self.ratio + 0.5)


def _collect(rows, target, ids):
    """rows: (profile id, share 0..1, time), oldest first. The best share and when the pass mark was first reached."""
    results = {i: Result() for i in ids}
    for profile_id, ratio, moment in rows:
        result = results[profile_id]
        result.ratio = max(result.ratio, min(ratio, 1.0))
        if result.done_at is None and 100 * ratio >= target - 1e-9:
            result.done_at = moment
    return results


def item_results(item, ids):
    """{profile id: Result} of one task for the listed users."""
    since = item.homework.created
    rows = []
    if item.kind == HomeworkItem.PROBLEM and item.problem_id:
        # A problem solved before the homework was set stays solved.
        data = Submission.objects.filter(user_id__in=ids, problem_id=item.problem_id, status='D', case_total__gt=0) \
            .order_by('date', 'id').values_list('user_id', 'case_points', 'case_total', 'date')
        rows = [(user, points / total, date) for user, points, total, date in data]
    elif item.kind == HomeworkItem.DECK and item.deck_id:
        # Only whole tests taken after the homework was set.
        size = item.min_questions or min(item.deck.cards_count, TEST_SIZE)
        data = DeckResult.objects.filter(profile_id__in=ids, deck_id=item.deck_id, created__gte=since,
                                         total__gte=size).order_by('created', 'id') \
            .values_list('profile_id', 'score', 'total', 'created')
        rows = [(user, score / total, date) for user, score, total, date in data if total]
    elif item.kind == HomeworkItem.ORT and item.ort_section:
        # A student whose time ran out with the page closed has not opened it since: grade those first.
        ort.finish_expired_of(ids)
        data = OrtAttempt.objects.filter(profile_id__in=ids, started__gte=since, finished__isnull=False,
                                         kind__in=OrtAttempt.COUNTED) \
            .order_by('finished', 'id').values_list('profile_id', 'by_section', 'finished')
        for user, sections, date in data:
            right, total = sections.get(item.ort_section, (0, 0))
            if total >= ORT_MIN_QUESTIONS:
                rows.append((user, right / total, date))
    elif item.kind == HomeworkItem.LESSON and item.lesson_id:
        data = CourseProgress.objects.filter(enrollment__profile_id__in=ids, lesson_id=item.lesson_id,
                                             completed_at__isnull=False) \
            .values_list('enrollment__profile_id', 'completed_at')
        rows = [(user, 1.0, date) for user, date in data]
    elif item.kind == HomeworkItem.EXAM and item.exam_id:
        # The counted attempt of each student, as the test's own settings choose it (best, last or first).
        from judge.utils import exams
        rows = sorted(exams.journal_rows(item.exam, set(ids)), key=lambda row: row[2])
    if item.first_only and item.kind in (HomeworkItem.DECK, HomeworkItem.ORT):
        # The rows are in the order the attempts were finished, and finishing is what shows the answers.
        first = {}
        for row in rows:
            first.setdefault(row[0], row)
        rows = list(first.values())
    return _collect(rows, item.target, ids)


def lesson_is_open_to(lesson, teacher_id):
    """Whether the class can open the lesson: a published course that is public or the teacher's own."""
    course = lesson.course
    if lesson.is_draft or course.is_deleted or course.is_hidden or course.status != Course.PUBLISHED:
        return False
    return course.access == Course.PUBLIC or course.author_id == teacher_id or \
        course.coauthors.filter(id=teacher_id).exists()


def item_view(item):
    """Title and address of a task; the address is None when the thing is gone or hidden."""
    if item.kind == HomeworkItem.PROBLEM and item.problem_id:
        problem = item.problem
        if problem.is_public and not problem.is_organization_private:
            return problem.name, reverse('problem_detail', args=(problem.code,))
    elif item.kind == HomeworkItem.DECK and item.deck_id:
        if not item.deck.is_deleted and not item.deck.is_hidden:
            return item.deck.title, reverse('deck_detail', args=(item.deck.key,))
    elif item.kind == HomeworkItem.ORT and item.ort_section:
        return ort.section_names().get(item.ort_section, item.ort_section), reverse('ort_home')
    elif item.kind == HomeworkItem.LESSON and item.lesson_id:
        course = item.lesson.course
        if lesson_is_open_to(item.lesson, item.homework.group.teacher_id):
            return '%s: %s' % (course.title, item.lesson.title), reverse('course_detail', args=(course.key,))
    elif item.kind == HomeworkItem.EXAM and item.exam_id:
        if not item.exam.is_deleted and not item.exam.is_hidden:
            return item.exam.title, reverse('exam_start', args=(item.exam.code,))
    return _('Задание больше не доступно'), None


def items_of(homework):
    items = list(homework.items.select_related('problem', 'deck', 'lesson__course', 'exam'))
    for item in items:
        item.homework = homework
        item.title, item.url = item_view(item)
    return items


@dataclass
class Cell:
    """One student's result of one homework."""
    auto: int = 0
    done: int = 0
    count: int = 0
    late: bool = False
    started: bool = False
    mark: HomeworkMark = None
    results: list = None

    @property
    def grade(self):
        """The teacher's mark when given, else the automatic one; None while nothing was done."""
        if self.mark is not None and self.mark.grade is not None:
            return self.mark.grade
        return self.auto if self.started else None

    @property
    def manual(self):
        return self.mark is not None and self.mark.grade is not None

    @property
    def complete(self):
        return bool(self.count) and self.done == self.count


def homework_cells(homework, ids, items=None):
    """{profile id: Cell} for the listed users."""
    items = items_of(homework) if items is None else items
    # A task whose thing was deleted can never be done, so it does not count against anybody.
    counted = [item.kind == HomeworkItem.ORT or bool(item.problem_id or item.deck_id or item.lesson_id or item.exam_id)
               for item in items]
    per_item = [item_results(item, ids) for item in items]
    marks = {m.profile_id: m for m in HomeworkMark.objects.filter(homework=homework, profile_id__in=ids)}
    cells = {}
    for profile_id in ids:
        results = [found[profile_id] for found in per_item]
        cell = Cell(count=sum(counted), results=list(zip(items, results)), mark=marks.get(profile_id))
        graded = [r for r, counts in zip(results, counted) if counts]
        if graded:
            cell.auto = int(100 * sum(r.ratio for r in graded) / len(graded) + 0.5)
        cell.done = sum(r.done for r in results)
        cell.started = any(r.ratio > 0 or r.done for r in results)
        if homework.due:
            cell.late = any(r.done and r.done_at > homework.due for r in results)
        cells[profile_id] = cell
    return cells


def members_of(group):
    members = list(group.members.filter(is_removed=False).select_related('profile__user'))
    for member in members:
        member.name = full_name(member.profile.user) or member.profile.username
    members.sort(key=lambda m: m.name.lower())
    return members


def journal(group):
    """(homework list oldest first, [{'member', 'cells', 'average'}])."""
    homeworks = list(group.homework.filter(is_deleted=False).order_by('created', 'id'))
    members = members_of(group)
    ids = [m.profile_id for m in members]
    tables = [homework_cells(homework, ids) for homework in homeworks]
    rows = []
    now = timezone.now()
    for member in members:
        cells = [table[member.profile_id] for table in tables]
        grades = []
        for homework, cell in zip(homeworks, cells):
            if cell.grade is not None:
                grades.append(cell.grade)
            elif missed(homework, member, cell, now):
                grades.append(0)
        rows.append({'member': member, 'cells': cells,
                     'average': int(sum(grades) / len(grades) + 0.5) if grades else None})
    return homeworks, rows


def missed(homework, member, cell, now):
    """Homework left undone counts as zero once its due date has passed, if the student was in the class then."""
    return bool(cell.count) and homework.due is not None and member.joined <= homework.due < now
