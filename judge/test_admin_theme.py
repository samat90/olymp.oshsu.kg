"""The admin pages: stock Django admin with the site's own theme."""
from django.contrib import admin as django_admin
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from judge.admin import JUDGE_SECTIONS
from judge.models import ProblemTranslation
from judge.models.tests.util import create_problem, create_user


def superuser(username='theme_admin'):
    user = create_user(username=username)
    user.is_staff = user.is_superuser = True
    user.save()
    return user


@override_settings(LANGUAGE_CODE='ru')
class AdminThemeTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.client.force_login(superuser())
        self.problem = create_problem(code='themeproblem', name='Тема')
        ProblemTranslation.objects.create(problem=self.problem, language='en', name='Theme', description='Text')
        ProblemTranslation.objects.create(problem=self.problem, language='ky', name='Тема', description='Шарт')

    def test_pages_use_the_new_theme(self):
        for url in (reverse('admin:index'), reverse('admin:judge_problem_changelist'),
                    reverse('admin:judge_problem_change', args=[self.problem.id])):
            html = self.client.get(url).content.decode()
            self.assertIn('admin/oshsu-admin.css', html, url)
            self.assertIn('oa-theme-toggle', html, url)
            self.assertIn('id="nav-sidebar"' if url != reverse('admin:index') else 'oa-grid', html, url)
            self.assertNotIn('wpadmin', html, url)

    def test_problem_page_shows_translations_open(self):
        response = self.client.get(reverse('admin:judge_problem_change', args=[self.problem.id]))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('id="bottombar"', html)
        self.assertIn('Английский: Theme', html)
        self.assertIn('Кыргызча: Тема', html)
        group = html.index('id="translations-group"')
        self.assertNotIn('collapse', html[html.rindex('<div', 0, group):group + 120])
        self.assertIn('<h1>Тема</h1>', html)

    def test_list_buttons_read_well(self):
        html = self.client.get(reverse('admin:judge_problem_changelist')).content.decode()
        self.assertIn('class="addlink">Добавить</a>', html)
        self.assertIn('Удалённые задачи', html)
        self.assertNotIn('Добавить задача', html)
        self.assertIn('data-oa-filter', html)

    def test_inline_add_link_has_no_broken_case(self):
        html = self.client.get(reverse('admin:judge_problem_change', args=[self.problem.id])).content.decode()
        self.assertIn('Добавить ещё', html)
        self.assertNotIn('Добавить еще один', html)

    def test_every_judge_model_has_a_section(self):
        placed = {name for _, names in JUDGE_SECTIONS for name in names}
        registered = {model.__name__ for model in django_admin.site._registry if model._meta.app_label == 'judge'}
        self.assertEqual(registered - placed, set())


@override_settings(LANGUAGE_CODE='ru')
class AdminHomeByRightsTest(TestCase):
    def test_teacher_with_contests_and_problems_sees_only_them(self):
        from django.contrib.auth.models import Permission
        user = create_user(username='narrow_staff')
        user.is_staff = True
        user.save()
        codes = ('add_contest', 'change_contest', 'add_problem', 'change_problem', 'view_all_submission')
        user.user_permissions.set(Permission.objects.filter(content_type__app_label='judge', codename__in=codes))
        client = Client()
        client.force_login(user)
        html = client.get(reverse('admin:index')).content.decode()
        for url in (reverse('admin:judge_contest_add'), reverse('admin:judge_contest_changelist'),
                    reverse('admin:judge_problem_add'), reverse('admin:judge_problem_changelist'),
                    reverse('admin_import_problem'), '/submissions/'):
            self.assertIn(f'href="{url}"', html, url)
        for url in (reverse('online_dashboard'), reverse('admin:auth_user_changelist'), reverse('admin_generate_users'),
                    reverse('admin:judge_quiz_changelist'), reverse('admin:judge_course_changelist'),
                    reverse('admin:judge_judge_changelist'), reverse('admin:judge_language_changelist'),
                    reverse('admin_deploy_status'), reverse('course_new')):
            self.assertNotIn(f'href="{url}"', html, url)

    def test_superuser_sees_every_section(self):
        client = Client()
        client.force_login(superuser('home_admin'))
        html = client.get(reverse('admin:index')).content.decode()
        for url in (reverse('online_dashboard'), reverse('admin:auth_user_changelist'),
                    reverse('admin:judge_quiz_changelist'), reverse('admin:judge_course_changelist'),
                    reverse('admin_deploy_status')):
            self.assertIn(f'href="{url}"', html, url)
