""""My problems": who may do what, what a teacher can put into a problem and what deleting does."""
import io
import os
import shutil
import tempfile
import zipfile

from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from judge.models import Language, LanguageLimit, Problem, ProblemData, ProblemGroup, ProblemType, Solution, \
    Submission, TeacherProblem, problem_data_storage
from judge.models.tests.util import create_contest, create_contest_problem, create_problem, create_user
from judge.utils import teacher_problems as logic


def make_zip(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return out.getvalue()


def archive(files=None, name='tests.zip'):
    files = {'1.in': '1 2\n', '1.out': '3\n', '2.in': '2 2\n', '2.out': '4\n'} if files is None else files
    return SimpleUploadedFile(name, make_zip(files), content_type='application/zip')


@override_settings(LANGUAGE_CODE='ru')
class TeacherCase(TestCase):
    fixtures = ['language_small.json']

    def setUp(self):
        # Test data goes to a temporary folder, never to the real problems folder.
        temporary = tempfile.mkdtemp()
        old = problem_data_storage._location
        for attribute in ('base_location', 'location'):
            problem_data_storage.__dict__.pop(attribute, None)
        problem_data_storage._location = temporary

        def restore():
            problem_data_storage._location = old
            for attribute in ('base_location', 'location'):
                problem_data_storage.__dict__.pop(attribute, None)
            shutil.rmtree(temporary, ignore_errors=True)
        self.addCleanup(restore)
        self.storage = temporary

        for name in logic.CATEGORIES:
            ProblemGroup.objects.get_or_create(name=name, defaults={'full_name': name})
        for name in logic.TOPICS:
            ProblemType.objects.get_or_create(name=name, defaults={'full_name': name})
        self.teacher = self.account('teacher', teacher=True)
        self.other = self.account('teacher2', teacher=True)
        self.student = self.account('student')

    def account(self, username, teacher=False):
        user = create_user(username=username)
        user.set_password('pass-word-1')
        user.save()
        user.profile.is_teacher = teacher
        user.profile.save()
        return user

    def sign_in(self, user):
        self.client.force_login(user)

    def form(self, **changes):
        data = {'name': 'Сумма', 'description': 'Найдите сумму.', 'category': 'training', 'topics': ['Математика'],
                'time_limit': '2', 'memory_mb': '128', 'checker': 'standard', 'archive': archive()}
        data.update(changes)
        return {key: value for key, value in data.items() if value is not None}

    def create(self, owner=None, **changes):
        self.sign_in(owner or self.teacher)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse('my_problem_new'), self.form(**changes))
        self.assertEqual(response.status_code, 302, getattr(response, 'content', b'')[-3000:])
        return TeacherProblem.objects.latest('id').problem

    def submit(self, problem, user, points=100):
        return Submission.objects.create(user=user.profile, problem=problem, language=Language.objects.first(),
                                         result='AC', status='D', points=points, case_points=points, case_total=100)


class AccessTest(TeacherCase):
    def urls(self, code):
        return [reverse('my_problem_edit', args=[code]), reverse('my_problem_delete', args=[code]),
                reverse('my_problem_tests', args=[code])]

    def test_guest_is_sent_to_the_login_page(self):
        for url in [reverse('my_problems'), reverse('my_problem_new')]:
            self.assertIn('/accounts/login/', self.client.get(url)['Location'])

    def test_student_gets_404_and_creates_nothing(self):
        self.sign_in(self.student)
        self.assertEqual(self.client.get(reverse('my_problems')).status_code, 404)
        self.assertEqual(self.client.post(reverse('my_problem_new'), self.form()).status_code, 404)
        self.assertEqual(Problem.objects.count(), 0)

    def test_another_teacher_cannot_see_change_delete_or_download(self):
        problem = self.create()
        self.sign_in(self.other)
        for url in self.urls(problem.code):
            self.assertEqual(self.client.get(url).status_code, 404, url)
        self.assertEqual(self.client.post(self.urls(problem.code)[0], self.form(name='Взлом')).status_code, 404)
        self.assertEqual(self.client.post(self.urls(problem.code)[1]).status_code, 404)
        problem.refresh_from_db()
        self.assertEqual((problem.name, TeacherProblem.objects.get().is_deleted), ('Сумма', False))
        self.assertNotContains(self.client.get(reverse('my_problems')), 'Сумма</b>')

    def test_a_problem_made_in_the_admin_is_not_mine_even_for_its_author(self):
        problem = create_problem(code='adminmade', authors=['teacher'])
        self.sign_in(self.teacher)
        for url in self.urls(problem.code):
            self.assertEqual(self.client.get(url).status_code, 404, url)
        self.assertEqual(self.client.post(self.urls(problem.code)[1]).status_code, 404)
        self.assertTrue(Problem.objects.filter(pk=problem.pk).exists())

    def test_removing_the_teacher_from_the_authors_takes_the_problem_away(self):
        problem = self.create()
        problem.authors.remove(self.teacher.profile)
        for url in self.urls(problem.code):
            self.assertEqual(self.client.get(url).status_code, 404, url)

    def test_taking_the_teacher_status_away_closes_the_section(self):
        problem = self.create()
        self.teacher.profile.is_teacher = False
        self.teacher.profile.save()
        self.assertEqual(self.client.get(reverse('my_problem_edit', args=[problem.code])).status_code, 404)

    def test_no_admin_pages_no_django_rights_no_contests(self):
        problem = self.create()
        self.teacher.refresh_from_db()
        self.assertFalse(self.teacher.is_staff)
        self.assertEqual(self.teacher.get_all_permissions(), set())
        self.assertFalse(Permission.objects.filter(user=self.teacher).exists())
        self.assertFalse(problem.is_editable_by(self.teacher))
        self.assertEqual(self.client.get(reverse('problem_data', args=[problem.code])).status_code, 404)
        self.assertEqual(self.client.get(reverse('admin:judge_problem_changelist')).status_code, 302)
        self.assertEqual(self.client.get(reverse('admin:judge_contest_add')).status_code, 302)

    def test_the_owner_sees_the_draft_and_others_do_not(self):
        problem = self.create()
        self.assertEqual(self.client.get(reverse('problem_detail', args=[problem.code])).status_code, 200)
        self.assertContains(self.client.get(reverse('problem_detail', args=[problem.code])),
                            reverse('my_problem_edit', args=[problem.code]))
        self.sign_in(self.student)
        self.assertEqual(self.client.get(reverse('problem_detail', args=[problem.code])).status_code, 404)

    def test_menu_link_only_for_teachers(self):
        self.sign_in(self.teacher)
        self.assertContains(self.client.get(reverse('user_page')), 'href="%s"' % reverse('my_problems'))
        self.sign_in(self.student)
        self.assertNotContains(self.client.get(reverse('user_page')), 'href="%s"' % reverse('my_problems'))

    def test_delete_needs_a_post_with_a_csrf_token(self):
        problem = self.create()
        url = reverse('my_problem_delete', args=[problem.code])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertTrue(Problem.objects.filter(pk=problem.pk).exists())
        strict = self.client_class(enforce_csrf_checks=True)
        strict.force_login(self.teacher)
        self.assertEqual(strict.post(url).status_code, 403)
        self.assertTrue(Problem.objects.filter(pk=problem.pk).exists())


class SaveTest(TeacherCase):
    def test_a_new_problem_follows_the_site_rules(self):
        problem = self.create(points='7', partial='', is_listed='')
        self.assertEqual((problem.points, problem.partial, problem.is_public, problem.time_limit,
                          problem.memory_limit), (100, True, False, 2, 128 * 1024))
        self.assertEqual(problem.group.name, 'training')
        self.assertEqual([t.name for t in problem.types.all()], ['Математика'])
        self.assertEqual(list(problem.authors.all()), [self.teacher.profile])
        self.assertTrue(problem.allowed_languages.exists())
        self.assertEqual([(c.input_file, c.output_file, c.points) for c in problem.cases.order_by('order')],
                         [('01.in', '01.out', 1), ('02.in', '02.out', 1)])
        with open(os.path.join(self.storage, problem.code, 'init.yml'), encoding='utf-8') as f:
            self.assertIn('archive: tests.zip', f.read())
        self.assertEqual(ProblemData.objects.get(problem=problem).feedback, '')

    def test_the_statement_cannot_carry_scripts(self):
        attack = ('Условие <script>alert(1)</script> <img src="x.png" onerror="alert(2)"> '
                  '<a href="javascript:alert(3)">link</a> [md](javascript:alert(4)) <iframe src="//evil"></iframe> '
                  '<svg onload="alert(5)"></svg>')
        problem = self.create(description=attack, is_public='on')
        Problem.objects.filter(pk=problem.pk).update(is_full_markup=True)
        self.client.post(reverse('my_problem_edit', args=[problem.code]),
                         self.form(description=attack, archive=None, is_public='on'))
        problem.refresh_from_db()
        self.assertFalse(problem.is_full_markup)
        page = self.client.get(reverse('problem_detail', args=[problem.code])).content.decode()
        for bad in ('<script>alert(1)', 'onerror="', 'href="javascript:', '<iframe src="//evil', '<svg onload'):
            self.assertNotIn(bad, page)

    def test_the_renderer_itself_drops_style_ids_and_unknown_classes(self):
        from judge.jinja2.markdown import markdown
        problem = self.create()
        Problem.objects.filter(pk=problem.pk).update(is_full_markup=True)
        problem = Problem.objects.get(pk=problem.pk)
        self.assertEqual(problem.markdown_style, 'problem-teacher')
        html = str(markdown('<div style="position:fixed" id="login" class="modal k">x</div>'
                            '<style>p{display:none}</style><noscript>y</noscript>\n\n```python\nprint(1)\n```\n',
                            problem.markdown_style))
        math = str(markdown('<math id="x"><mi href="javascript:alert(1)" id="y" mathcolor="red">a</mi></math>',
                            problem.markdown_style))
        self.assertIn('<mi', math)
        self.assertIn('mathcolor="red"', math)
        for bad in ('id=', 'href'):
            self.assertNotIn(bad, math)
        for bad in ('<style', 'style=', 'id=', 'modal', '<noscript', 'position:fixed'):
            self.assertNotIn(bad, html)
        self.assertIn('class="nb"', html)
        self.assertIn('print', html)
        self.assertEqual(create_problem(code='plain').markdown_style, 'problem')

    def test_style_tags_are_refused(self):
        self.sign_in(self.teacher)
        for text in ('<style>body{display:none}</style>', '< NoScript >x',
                     '<div style="position:fixed;top:0;left:0;width:100%;height:100%">fake login</div>'):
            self.assertEqual(self.client.post(reverse('my_problem_new'), self.form(description=text)).status_code, 200)
        self.assertEqual(Problem.objects.count(), 0)

    def test_codes_do_not_collide(self):
        taken = create_problem(code='placeholder')
        Problem.objects.filter(pk=taken.pk).update(code='t%06d' % (taken.pk + 1))
        with override_settings(DMOJ_NUMERIC_PROBLEM_CODES=False):
            first, second = self.create(), self.create()
        self.assertEqual(len({first.code, second.code, Problem.objects.get(pk=taken.pk).code}), 3)

    @override_settings(DMOJ_NUMERIC_PROBLEM_CODES=True)
    def test_numbers_on_the_server(self):
        problem = self.create()
        self.assertEqual(problem.code, '%06d' % problem.pk)
        self.assertTrue(os.path.isfile(os.path.join(self.storage, problem.code, 'init.yml')))

    def test_foreign_category_topic_and_limits_are_refused(self):
        ProblemGroup.objects.create(name='acmp', full_name='ACMP')
        ProblemType.objects.create(name='Своя тема', full_name='Своя тема')
        self.sign_in(self.teacher)
        for changes in ({'category': 'acmp'}, {'topics': ['Своя тема']}, {'topics': []}, {'time_limit': '60'},
                        {'memory_mb': '4096'}, {'checker': 'identical'}):
            response = self.client.post(reverse('my_problem_new'), self.form(**changes))
            self.assertEqual(response.status_code, 200, changes)
        self.assertEqual(Problem.objects.count(), 0)
        self.assertEqual(ProblemGroup.objects.filter(name='acmp').count(), 1)

    def test_bad_archives_are_explained_and_create_nothing(self):
        self.sign_in(self.teacher)
        many = {}
        for i in range(logic.MAX_TESTS + 1):
            many.update({'%d.in' % i: '1', '%d.out' % i: '1'})
        bad = [None, SimpleUploadedFile('tests.zip', b'not a zip'), archive(name='tests.rar'), archive({}),
               archive({'1.in': 'x'}), archive(many)]
        for upload in bad:
            response = self.client.post(reverse('my_problem_new'), self.form(archive=upload))
            self.assertEqual(response.status_code, 200, upload)
        self.assertEqual(Problem.objects.count(), 0)

    def test_unpacked_size_is_limited(self):
        limit, logic.MAX_UNPACKED_BYTES = logic.MAX_UNPACKED_BYTES, 10
        self.addCleanup(setattr, logic, 'MAX_UNPACKED_BYTES', limit)
        with self.assertRaises(logic.TestsError):
            logic.read_tests(archive({'1.in': 'x' * 100, '1.out': '1'}))

    def test_edit_keeps_tests_unless_a_good_archive_comes(self):
        problem = self.create()
        url = reverse('my_problem_edit', args=[problem.code])
        LanguageLimit.objects.create(problem=problem, language=Language.objects.first(), time_limit=9,
                                     memory_limit=65536)
        response = self.client.post(url, self.form(name='Новая', archive=None, is_public='on', category='olympiad'))
        self.assertEqual(response.status_code, 302)
        problem.refresh_from_db()
        self.assertEqual((problem.name, problem.is_public, problem.group.name, problem.cases.count()),
                         ('Новая', True, 'olympiad', 2))
        self.assertIsNotNone(problem.date)
        self.assertFalse(problem.language_limits.exists())

        self.assertEqual(self.client.post(url, self.form(archive=SimpleUploadedFile('t.zip', b'bad'))).status_code, 200)
        self.assertEqual(problem.cases.count(), 2)

        self.client.post(url, self.form(archive=archive({'a.in': '1', 'a.out': '1'}), checker='floats'))
        self.assertEqual(problem.cases.count(), 1)
        data = ProblemData.objects.get(problem=problem)
        self.assertEqual((data.checker, data.checker_args, data.feedback), ('floats', '{"precision": 6}', ''))

    def test_the_owner_downloads_the_tests(self):
        problem = self.create()
        response = self.client.get(reverse('my_problem_tests', args=[problem.code]))
        self.assertEqual(response.status_code, 200)
        names = zipfile.ZipFile(io.BytesIO(b''.join(response.streaming_content))).namelist()
        self.assertEqual(sorted(names), ['01.in', '01.out', '02.in', '02.out'])

    def test_unfinished_contest_locks_the_problem(self):
        problem = self.create()
        contest = create_contest(key='later', start_time=timezone.now() + timezone.timedelta(days=1),
                                 end_time=timezone.now() + timezone.timedelta(days=2))
        create_contest_problem(contest=contest, problem=problem)
        self.client.post(reverse('my_problem_edit', args=[problem.code]), self.form(name='Подмена', is_public='on'))
        self.client.post(reverse('my_problem_delete', args=[problem.code]))
        problem.refresh_from_db()
        self.assertEqual((problem.name, problem.is_public), ('Сумма', False))
        self.assertFalse(TeacherProblem.objects.get().is_deleted)


class DeleteTest(TeacherCase):
    def delete(self, problem):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse('my_problem_delete', args=[problem.code]))
        self.assertRedirects(response, reverse('my_problems'), fetch_redirect_response=False)

    def test_untouched_problem_is_deleted_with_its_files(self):
        keep = self.create()
        problem = self.create()
        self.submit(problem, self.teacher)
        self.delete(problem)
        self.assertFalse(Problem.objects.filter(pk=problem.pk).exists())
        self.assertFalse(os.path.exists(os.path.join(self.storage, problem.code)))
        self.assertTrue(os.path.exists(os.path.join(self.storage, keep.code)))

    def test_with_other_peoples_submissions_it_is_only_hidden(self):
        problem = self.create(is_public='on')
        submission = self.submit(problem, self.student)
        self.delete(problem)
        problem.refresh_from_db()
        self.assertEqual((problem.is_public, problem.is_listed), (False, False))
        self.assertTrue(Submission.objects.filter(pk=submission.pk).exists())
        self.assertTrue(os.path.exists(os.path.join(self.storage, problem.code, 'init.yml')))
        self.assertTrue(TeacherProblem.objects.get().is_deleted)
        self.assertEqual(self.client.get(reverse('my_problem_edit', args=[problem.code])).status_code, 404)

    def test_a_problem_of_a_finished_contest_is_hidden(self):
        problem = self.create()
        contest = create_contest(key='past', start_time=timezone.now() - timezone.timedelta(days=2),
                                 end_time=timezone.now() - timezone.timedelta(days=1))
        create_contest_problem(contest=contest, problem=problem)
        self.delete(problem)
        self.assertTrue(Problem.objects.filter(pk=problem.pk).exists())
        self.assertTrue(contest.contest_problems.exists())


class MyProblemsListTest(TeacherCase):
    def admin_account(self):
        user = self.account('boss')
        user.is_superuser = True
        user.is_staff = True
        user.save()
        return user

    def test_superuser_sees_site_problems_with_authored_first(self):
        boss = self.admin_account()
        create_problem(code='sitemade', name='Задача сайта', authors=['teacher'])
        mine = create_problem(code='bossmade', name='Моя задача', authors=['boss'])
        self.sign_in(boss)
        response = self.client.get(reverse('my_problems'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Задача сайта')
        self.assertContains(response, reverse('admin:judge_problem_change', args=(mine.id,)))
        content = response.content.decode()
        self.assertLess(content.index('Моя задача'), content.index('Задача сайта'))

    def test_superuser_search(self):
        boss = self.admin_account()
        create_problem(code='alpha', name='Альфа')
        create_problem(code='beta', name='Бета')
        self.sign_in(boss)
        response = self.client.get(reverse('my_problems'), {'q': 'alph'})
        self.assertContains(response, 'Альфа')
        self.assertNotContains(response, 'Бета')

    def test_next_page_by_link(self):
        boss = self.admin_account()
        for number in range(35):
            create_problem(code='bulk%02d' % number, name='Массовая %02d' % number)
        self.sign_in(boss)
        first = self.client.get(reverse('my_problems'))
        self.assertContains(first, 'data-infinite="#tp-rows"')
        self.assertContains(self.client.get(reverse('my_problems'), {'page': 2}), 'Массовая')

    def test_teacher_still_sees_only_own_problems(self):
        own = self.create()
        create_problem(code='adminmade', name='Чужая', authors=['teacher'])
        self.sign_in(self.teacher)
        response = self.client.get(reverse('my_problems'))
        self.assertContains(response, own.name)
        self.assertNotContains(response, 'Чужая')


class EditorialTest(TeacherCase):
    def test_a_teacher_writes_shows_and_hides_the_editorial(self):
        cache.clear()
        problem = self.create(is_public='on', editorial='Сложите числа.', editorial_public='on')
        solution = Solution.objects.get(problem=problem)
        self.assertTrue(solution.is_public)
        self.assertEqual(list(solution.authors.all()), [self.teacher.profile])
        page = reverse('problem_editorial', args=[problem.code])
        self.assertContains(self.client.get(page), 'Сложите числа.')
        response = self.client.get(reverse('problem_list'))
        self.assertContains(response, 'class="editorial"')

        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('my_problem_edit', args=[problem.code]),
                             self.form(is_public='on', editorial='', editorial_public='on', archive=None))
        self.assertFalse(Solution.objects.get(problem=problem).is_public)

    def test_no_editorial_means_no_column_and_no_filter(self):
        cache.clear()
        problem = self.create(is_public='on')
        self.assertFalse(Solution.objects.filter(problem=problem).exists())
        response = self.client.get(reverse('problem_list') + '?has_public_editorial=1')
        self.assertNotContains(response, 'class="editorial"')
        self.assertNotContains(response, 'id="has_public_editorial"')
        self.assertContains(response, problem.name)
