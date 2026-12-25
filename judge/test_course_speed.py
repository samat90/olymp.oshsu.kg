from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from judge.models import CourseAttempt, CourseBlock, CourseEnrollment, CourseProgress, CourseWork, Submission, \
    Language
from judge.models.tests.util import create_problem, create_user
from judge.test_courses import CourseBase, add_block, add_lesson, add_test, make_course
from judge.utils import course_logic as logic


class CourseSpeedTests(CourseBase):
    """A big course (many practice problems) must not cost a query per problem and per learner."""

    def build(self, problems, learners):
        course = make_course(self.teacher)
        lesson = add_lesson(course)
        quiz = add_test(lesson)
        task = add_block(lesson, CourseBlock.ASSIGNMENT, points=10)
        language = Language.objects.first() or Language.objects.create(key='PY3', name='Python 3')
        made = []
        for n in range(problems):
            problem = create_problem(code='spd%d_%d' % (course.id, n))
            made.append(add_block(lesson, CourseBlock.PROBLEM, points=10, problem=problem))
        enrollments = []
        for n in range(learners):
            user = create_user(username='spd%d_%d' % (course.id, n))
            enrollment = CourseEnrollment.objects.create(course=course, profile=user.profile)
            CourseProgress.objects.create(enrollment=enrollment, lesson=lesson)
            CourseAttempt.objects.create(enrollment=enrollment, block=quiz, score=n % 5, total=5, answers={})
            CourseWork.objects.create(enrollment=enrollment, block=task, text='x', status=CourseWork.GRADED,
                                      grade=n % 10)
            # Each learner solved a different share of each problem, with a worse earlier try.
            for i, block in enumerate(made):
                for points in (1, (n + i) % 11):
                    Submission.objects.create(user=user.profile, problem=block.problem, language=language,
                                              status='D', case_points=points, case_total=10)
            enrollments.append(enrollment)
        return course, enrollments

    def count_students_page(self, course):
        client = self.login(self.teacher)
        url = reverse('course_students', args=[course.key])
        client.get(url)  # warm the per-site caches
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(client.get(url).status_code, 200)
        return len(queries)

    def test_students_page_queries_do_not_grow(self):
        small = self.count_students_page(self.build(problems=2, learners=2)[0])
        big = self.count_students_page(self.build(problems=12, learners=12)[0])
        self.assertLessEqual(big, small + 2)

    def test_one_learner_queries_do_not_grow_with_problems(self):
        counts = []
        for problems in (2, 12):
            enrollment = self.build(problems, 1)[1][0]
            enrollment = CourseEnrollment.objects.select_related('course', 'profile').get(id=enrollment.id)
            with CaptureQueriesContext(connection) as queries:
                logic.build_progress(enrollment)
            counts.append(len(queries))
        self.assertEqual(counts[0], counts[1])

    def test_batched_progress_equals_single(self):
        course, enrollments = self.build(problems=4, learners=5)
        lessons, blocks = logic.ordered_lessons(course), logic.blocks_by_lesson(course)
        activity = logic.load_activity(enrollments, blocks)
        for enrollment in enrollments:
            together = logic.build_progress(enrollment, lessons, blocks, activity)
            expected = {}
            for block in blocks[lessons[0].id]:
                if block.type == CourseBlock.PROBLEM:
                    expected[block.id] = round(logic.problem_ratio(enrollment.profile, block.problem_id) * 10, 2)
            self.assertEqual({i: together.states[i].score for i in expected}, expected)
            alone = logic.build_progress(enrollment, lessons, blocks)
            self.assertEqual(
                [(s.score, s.done, s.attempts) for s in together.states.values()],
                [(s.score, s.done, s.attempts) for s in alone.states.values()])
            self.assertEqual((together.percent, together.score_percent), (alone.percent, alone.score_percent))
