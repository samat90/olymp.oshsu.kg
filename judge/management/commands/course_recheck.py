import bisect
import json
from collections import Counter, defaultdict

from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone

from judge.models import Course, CourseBlock, CourseEnrollment, CourseWork, MiscConfig, SolutionCheck, Submission
from judge.utils import course_grader, course_logic as logic, course_revoke, gradebook, solution_checks, work_checks

DONE_KEY = 'course_recheck_v2'   # v2: the pass mark of 60% for regular courses


class Command(BaseCommand):
    help = ('Judges every handed-in course work by the rules of judge/utils/work_checks.py, lowers the grades of '
            'copied work, holds back copied solutions of course problems (judge/utils/solution_checks.py), recounts '
            'the courses and takes back the certificates no longer earned. Grades given by a teacher and solutions '
            'a teacher cleared stay. Running it again gives the same result.')

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true', help='do nothing when it has already been run')
        parser.add_argument('--course', help='only this course (its key)')

    def handle(self, *args, **options):
        if options['once'] and MiscConfig.objects.filter(key=DONE_KEY).exists():
            self.stdout.write('The course works were rechecked earlier.')
            return
        cfg = work_checks.config()
        self.code_cfg = solution_checks.config()
        courses = Course.objects.all()
        if options.get('course'):
            courses = courses.filter(key=options['course'])
        totals = Counter()
        per_course = {}
        for course in courses.order_by('id'):
            self.reasons = {'zeroed_by': Counter(), 'held_by': Counter()}
            self.given_back = set()   # learners whose points went up
            before = self.snapshot(course)
            counts = self.recheck_course(course, cfg)
            if before is not None:
                after = self.snapshot(course)
                per_course[course.title[:60]] = dict(counts, before=before, after=after,
                                                     **{k: dict(v) for k, v in self.reasons.items()})
                self.stdout.write('%s: %s -> %s; zeroed by %s; held by %s' % (
                    course.title[:60], self.line(before), self.line(after),
                    dict(self.reasons['zeroed_by']), dict(self.reasons['held_by'])))
            totals.update(counts)
        summary = {'at': timezone.now().isoformat(), 'total': dict(totals), 'courses': per_course}
        if options['once'] or not options.get('course'):
            value = json.dumps(summary, ensure_ascii=False)
            MiscConfig.objects.update_or_create(key=DONE_KEY, defaults={'value': value})
        self.stdout.write('Works judged: %(works)d, lowered: %(lowered)d, zeroed: %(zeroed)d, solutions judged: '
                          '%(solutions)d, held back: %(held)d, halved: %(halved)d, raised: %(raised)d, '
                          'learners affected: %(learners)d, learners with points given back: %(given_back)d, '
                          'certificates '
                          'revoked: %(revoked)d, partly revoked: %(partial)d, courses unfinished: %(unfinished)d' % {
                              k: totals.get(k, 0) for k in ('works', 'lowered', 'zeroed', 'solutions', 'held', 'halved',
                                                            'raised', 'learners', 'given_back', 'revoked',
                                                            'partial', 'unfinished')})

    def recheck_course(self, course, cfg):
        counts = Counter()
        history = work_checks.History(preloaded=True)
        for row in CourseWork.objects.filter(block__lesson__course=course).order_by('submitted', 'id') \
                .values_list('id', 'enrollment_id', 'block_id', 'submitted', 'text'):
            history.add(*row)
        # The newest version of each work, unless a teacher graded it; old works waiting for the teacher only
        # because of the former «almost certain» level are judged too: nothing waits any more.
        works = logic.latest_works().filter(block__lesson__course=course).filter(
            Q(status=CourseWork.GRADED, graded_by=None) |
            Q(status=CourseWork.PENDING, checked_by_ai=True, ai_level__gte=work_checks.CERTAIN)) \
            .select_related('block__lesson__course', 'enrollment').order_by('submitted', 'id')
        affected = set()
        tasks = {}
        for work in works.iterator(chunk_size=500):
            counts['works'] += 1
            block = work.block
            maximum = logic.block_max(block)
            before = work.grade
            original = work.ai_original_grade if work.ai_original_grade is not None else work.grade
            if original is None:
                continue
            if block.id not in tasks:
                tasks[block.id] = block.text or ''
            probability = work.ai_probability if work.checked_by_ai else None
            answer = course_grader.answer_text(work)
            grade, kept, level, signals = work_checks.judge(work, probability, answer, original, maximum, cfg,
                                                            tasks[block.id], history)
            changed = (grade != before or kept != work.ai_original_grade or level != work.ai_level or
                       signals != (work.signals or {}) or work.status != CourseWork.GRADED)
            if not changed:
                continue
            CourseWork.objects.filter(id=work.id).update(
                grade=grade, ai_original_grade=kept, ai_level=level, signals=signals, status=CourseWork.GRADED,
                graded_at=work.graded_at or timezone.now())
            if grade is not None and before is not None and grade < before:
                counts['lowered'] += 1
                if grade == 0:
                    counts['zeroed'] += 1
                    self.reasons['zeroed_by'].update(signals.get('why') or ['grade'])
            if grade is not None and before is not None and grade > before:
                counts['raised'] += 1
                self.given_back.add(work.enrollment_id)
            if grade != before or work.status != CourseWork.GRADED:
                affected.add(work.enrollment_id)
        affected |= self.recheck_solutions(course, counts)
        counts['learners'] = len(affected)
        counts['given_back'] = len(self.given_back)
        # Certificates of learners whose assignments are below full points: they may no longer be earned (a grade
        # lowered here, or by the stricter check of the model).
        machine = set(logic.latest_works().filter(block__lesson__course=course, graded_by=None,
                                                  status=CourseWork.GRADED)
                      .values_list('enrollment_id', flat=True).distinct())
        holders = CourseEnrollment.objects.filter(course=course).filter(
            Q(completed_at__isnull=False) | Q(certificate_code__isnull=False))
        if course.kind:
            holders = holders.filter(Q(id__in=machine) | Q(id__in=affected))
        for enrollment in CourseEnrollment.objects.filter(id__in=affected).select_related('course', 'profile'):
            logic.refresh(enrollment)
        for enrollment in holders.select_related('course', 'profile'):
            action = course_revoke.recheck(enrollment)
            if action in (course_revoke.REVOKED, course_revoke.PARTIAL, course_revoke.UNFINISHED):
                counts[action] += 1
        return counts

    def recheck_solutions(self, course, counts):
        """Judges the accepted solutions of the course's problems sent before the editor recorded typing; returns the
        enrollments whose solutions stopped counting."""
        problems = set(CourseBlock.objects.filter(lesson__course=course, type=CourseBlock.PROBLEM,
                                                  problem__isnull=False).values_list('problem_id', flat=True))
        enrollments = dict(CourseEnrollment.objects.filter(course=course).values_list('profile_id', 'id'))
        if not problems or not enrollments:
            return set()
        timeline = defaultdict(list)   # user -> [(date, problem)] sorted
        for user_id, problem_id, date in Submission.objects.filter(user_id__in=enrollments) \
                .order_by('date').values_list('user_id', 'problem_id', 'date'):
            timeline[user_id].append((date, problem_id))
        affected = set()
        for problem_id in sorted(problems):
            rows = list(Submission.objects.filter(problem_id=problem_id, source__isnull=False).order_by('date', 'id')
                        .values_list('id', 'user_id', 'date', 'status', 'case_points', 'language__key',
                                     'source__source'))
            checks = {c.submission_id: c for c in SolutionCheck.objects.filter(submission__problem_id=problem_id)}
            earlier = []   # (id, user, shingles), oldest first
            for sub_id, user_id, date, status, points, language, code in rows:
                if user_id in enrollments and status == 'D' and (points or 0) > 0:
                    check = checks.get(sub_id)
                    if check is None or (check.signals is None and not check.cleared):
                        others = [(i, sh) for i, u, sh in reversed(earlier) if u != user_id][:solution_checks.LOOK_BACK]
                        facts = solution_checks.Facts(date, code, language, None, None,
                                                      self.previous(timeline[user_id], date, problem_id), others)
                        level, why = solution_checks.assess(facts, self.code_cfg)
                        counts['solutions'] += 1
                        if check is None:
                            check = SolutionCheck.objects.create(submission_id=sub_id, signals=None, level=level,
                                                                 why=why)
                            was = 0
                        else:
                            was = check.level
                            if (check.level, check.why) != (level, why):
                                SolutionCheck.objects.filter(id=check.id).update(level=level, why=why)
                        if level >= solution_checks.CERTAIN:
                            counts['held'] += 1
                            self.reasons['held_by'].update(why.get('why') or ())
                        elif level:
                            counts['halved'] += 1
                        if level != was:
                            affected.add(enrollments[user_id])
                        if level < was:
                            counts['raised'] += 1
                            self.given_back.add(enrollments[user_id])
                earlier.append((sub_id, user_id, solution_checks.shingles(code)))
        return affected

    @staticmethod
    def snapshot(course):
        """Learners who did anything in the course: their average score, marks and certificates."""
        enrollments = list(CourseEnrollment.objects.filter(course=course).select_related('course', 'profile'))
        if not enrollments:
            return None
        lessons, blocks = logic.ordered_lessons(course), logic.blocks_by_lesson(course)
        activity = logic.load_activity(enrollments, blocks)
        book = gradebook.config(course)
        scores, marks, below = [], Counter(), 0
        for enrollment in enrollments:
            active = activity.attempts.get(enrollment.id) or activity.works.get(enrollment.id) or \
                any(key[0] == enrollment.profile_id for key in activity.ratios)
            if not active:
                continue
            progress = logic.build_progress(enrollment, lessons, blocks, activity)
            if progress.score_percent is None:
                continue
            scores.append(progress.score_percent)
            below += not course.kind and progress.score_percent < course.pass_percent
            marks[str(gradebook.mark_of(progress.score_percent, book))] += 1
        return {'learners': len(scores), 'average': round(sum(scores) / len(scores), 1) if scores else None,
                'marks': dict(sorted(marks.items(), reverse=True)),
                'certificates': sum(1 for e in enrollments if e.certificate_code),
                'below_pass': below, 'pass_percent': 0 if course.kind else course.pass_percent}

    @staticmethod
    def line(stats):
        if not stats:
            return '-'
        return ('learners %(learners)s, average %(average)s%%, marks %(marks)s, certificates %(certificates)s, '
                'below %(pass_percent)s%%: %(below_pass)s' % stats)

    @staticmethod
    def previous(timeline, date, problem_id):
        """The date of the learner's latest solution of another problem before `date`."""
        i = bisect.bisect_left(timeline, (date,)) - 1
        while i >= 0:
            if timeline[i][1] != problem_id and timeline[i][0] < date:
                return timeline[i][0]
            i -= 1
        return None
