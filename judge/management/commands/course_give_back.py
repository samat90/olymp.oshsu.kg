"""Gives back 70% of the points that old course work lost on 18.12.2026 (judge/utils/give_back.py).

Old works lowered by the copy checks keep 70% of the grade they had before the cap; old answers the model graded
again that day keep 70% of the full points they had counted with; held old solutions of course problems count 70%
of their result. Grades given by a teacher stay. Certificates are not given for these points. What was given back
is kept in MiscConfig 'course_give_back'.
"""
import json
from collections import Counter, defaultdict

from django.core.management.base import BaseCommand

from judge.models import CourseBlock, CourseEnrollment, CourseWork, MiscConfig, SolutionCheck
from judge.utils import course_logic as logic, give_back

DONE_KEY = 'course_give_back'


class Command(BaseCommand):
    help = 'gives back 70% of the points old course work lost in the strict recount of 18.12.2026'

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true', help='do nothing when it has already been run')

    def handle(self, *args, **options):
        if options['once'] and MiscConfig.objects.filter(key=DONE_KEY).exists():
            self.stdout.write('The points of old course work were given back earlier.')
            return
        works, solutions = Counter(), Counter()
        learners = defaultdict(set)   # course title -> enrollment ids
        affected = set()
        for work in logic.latest_works().filter(status=CourseWork.GRADED, graded_by=None,
                                                submitted__lt=give_back.OLD_BEFORE) \
                .select_related('block__lesson__course').iterator(chunk_size=500):
            previous = self.previous(work)
            if previous is None:
                continue
            kept = give_back.lifted(work, work.grade, previous, logic.block_max(work.block))
            if kept is None:
                continue
            CourseWork.objects.filter(id=work.id).update(grade=kept[0], signals=kept[1])
            title = work.block.lesson.course.title[:60]
            works[title] += 1
            learners[title].add(work.enrollment_id)
            affected.add(work.enrollment_id)

        checks = SolutionCheck.objects.filter(level__gt=0, cleared=False, restored=0, signals__isnull=True,
                                              submission__date__lt=give_back.OLD_BEFORE)
        rows = list(checks.values_list('id', 'submission__user_id', 'submission__problem_id'))
        SolutionCheck.objects.filter(id__in=[row[0] for row in rows]).update(restored=give_back.SHARE)
        courses = defaultdict(set)   # problem -> course ids
        for problem_id, course_id in CourseBlock.objects.filter(
                type=CourseBlock.PROBLEM, problem_id__in={row[2] for row in rows}) \
                .values_list('problem_id', 'lesson__course_id'):
            courses[problem_id].add(course_id)
        enrollments = {(e.profile_id, e.course_id): e for e in CourseEnrollment.objects.filter(
            profile_id__in={row[1] for row in rows}).select_related('course')}
        pairs = set()
        for _, user_id, problem_id in rows:
            for course_id in courses.get(problem_id, ()):
                enrollment = enrollments.get((user_id, course_id))
                if enrollment is None:
                    continue
                title = enrollment.course.title[:60]
                if (enrollment.id, problem_id) not in pairs:
                    pairs.add((enrollment.id, problem_id))
                    solutions[title] += 1
                learners[title].add(enrollment.id)
                affected.add(enrollment.id)

        for enrollment in CourseEnrollment.objects.filter(id__in=affected).select_related('course', 'profile'):
            logic.refresh(enrollment)
        per_course = {title: {'works': works[title], 'solutions': solutions[title], 'learners': len(ids)}
                      for title, ids in sorted(learners.items())}
        total = {'works': sum(works.values()), 'solutions': sum(solutions.values()), 'learners': len(affected)}
        MiscConfig.objects.update_or_create(key=DONE_KEY, defaults={'value': json.dumps(
            {'share': give_back.SHARE, 'total': total, 'courses': per_course}, ensure_ascii=False)})
        self.stdout.write('Points given back: works %(works)d, solutions %(solutions)d, learners %(learners)d' % total)

    @staticmethod
    def previous(work):
        """The points the work had before the strict recount, or None when it lost nothing."""
        grade = work.grade or 0
        previous = None
        if work.ai_original_grade is not None and work.ai_original_grade > grade:
            previous = work.ai_original_grade   # lowered by the copy checks
        if work.checked_by_ai and work.graded_at is not None and work.graded_at >= give_back.MODEL_RECHECK_FROM \
                and work.submitted < give_back.MODEL_RECHECK_FROM:
            previous = max(previous or 0, logic.block_max(work.block))   # graded again by the model: it had full points
        return previous
