from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from judge.bridge.daemon import unfinished_submissions
from judge.bridge.judge_list import JudgeList
from judge.judge_priority import (BATCH_REJUDGE_PRIORITY, CONTEST_SUBMISSION_PRIORITY, DEFAULT_PRIORITY,
                                  REJUDGE_PRIORITY, submission_priority)
from judge.models import Language, Submission, SubmissionSource
from judge.models.tests.util import CommonDataMixin, create_problem


class FakeJudge:
    tier = 1
    load = 0
    is_disabled = False

    def __init__(self, name, log):
        self.name = name
        self.log = log
        self._working = False

    @property
    def working(self):
        return bool(self._working)

    def can_judge(self, problem, language, judge_id=None):
        return True

    def submit(self, id, problem, language, source):
        self._working = id
        self.log.append(id)

    def disconnect(self, force=False):
        pass

    def get_current_submission(self):
        return self._working or None


class SubmissionPriorityTest(SimpleTestCase):
    def test_order(self):
        self.assertEqual(submission_priority(True), CONTEST_SUBMISSION_PRIORITY)
        self.assertEqual(submission_priority(False), DEFAULT_PRIORITY)
        self.assertEqual(submission_priority(True, rejudge=True), REJUDGE_PRIORITY)
        self.assertEqual(submission_priority(True, rejudge=True, batch_rejudge=True), BATCH_REJUDGE_PRIORITY)
        self.assertLess(CONTEST_SUBMISSION_PRIORITY, DEFAULT_PRIORITY)
        self.assertLess(DEFAULT_PRIORITY, REJUDGE_PRIORITY)
        self.assertLess(REJUDGE_PRIORITY, BATCH_REJUDGE_PRIORITY)


class JudgeQueueOrderTest(SimpleTestCase):
    def setUp(self):
        self.log = []
        self.judges = JudgeList()

    def send(self, id, priority):
        self.judges.judge(id, 'aplusb', 'PY3', '', None, priority)

    def add_judge(self, name):
        judge = FakeJudge(name, self.log)
        self.judges.register(judge)
        return judge

    def test_waiting_solutions_go_by_priority(self):
        judge = self.add_judge('judge1')
        self.send(1, DEFAULT_PRIORITY)
        self.send(2, BATCH_REJUDGE_PRIORITY)
        self.send(3, REJUDGE_PRIORITY)
        self.send(4, DEFAULT_PRIORITY)
        self.send(5, CONTEST_SUBMISSION_PRIORITY)
        self.send(6, CONTEST_SUBMISSION_PRIORITY)
        while judge.working:
            self.judges.on_judge_free(judge, judge._working)
        self.assertEqual(self.log, [1, 5, 6, 4, 3, 2])

    def test_rechecks_leave_one_judge_free(self):
        self.add_judge('judge1')
        self.add_judge('judge2')
        self.send(1, BATCH_REJUDGE_PRIORITY)
        self.send(2, BATCH_REJUDGE_PRIORITY)
        self.send(3, REJUDGE_PRIORITY)
        self.assertEqual(self.log, [1])
        self.send(4, CONTEST_SUBMISSION_PRIORITY)
        self.assertEqual(self.log, [1, 4])

    def test_practice_uses_both_judges(self):
        self.add_judge('judge1')
        self.add_judge('judge2')
        self.send(1, DEFAULT_PRIORITY)
        self.send(2, DEFAULT_PRIORITY)
        self.assertEqual(self.log, [1, 2])


class RestartPriorityTest(CommonDataMixin, TestCase):
    def test_a_waiting_recheck_is_told_apart(self):
        problem = create_problem(code='queued', is_public=True)
        language = Language.get_python3()
        ids = []
        for rejudged_date in (None, timezone.now()):
            submission = Submission.objects.create(user=self.users['normal'].profile, problem=problem,
                                                   language=language, status='QU', rejudged_date=rejudged_date)
            SubmissionSource.objects.create(submission=submission, source='pass')
            ids.append(submission.id)
        rows = unfinished_submissions()
        self.assertEqual([(row[0], row[5] is not None) for row in rows], [(ids[0], False), (ids[1], True)])
