"""Topics and categories of problems follow the language of the site: Russian, Kyrgyz or English. Names come
from the admin fields, a topic without a translation stays in Russian."""
import importlib

from django.apps import apps
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone, translation

from judge.models import Language, ProblemGroup, ProblemType, Submission, taxon_label
from judge.models.tests.util import create_contest, create_contest_participation, create_contest_problem, \
    create_problem, create_user
from judge.utils import teacher_problems as logic

migration = importlib.import_module('judge.migrations.0247_topic_names')

NAMES = {'ru': 'Графы', 'ky': 'Графтар', 'en': 'Graphs'}


def client_in(language, user=None):
    client = Client(HTTP_ACCEPT_LANGUAGE=language)
    client.cookies['django_language'] = language
    if user is not None:
        client.force_login(user)
    return client


@override_settings(LANGUAGE_CODE='ru')
class TopicNamesTest(TestCase):
    def test_every_topic_and_category_has_both_names(self):
        for model in (ProblemType, ProblemGroup):
            for row in model.objects.all():
                self.assertTrue(row.full_name_ky and row.full_name_en, row.name)
        for key in logic.TOPICS:
            self.assertIn(key, migration.TOPICS)
        for key in logic.CATEGORIES:
            self.assertIn(key, migration.CATEGORIES)

    def test_names_are_short_and_differ_from_keys(self):
        for ky, en in list(migration.TOPICS.values()) + list(migration.CATEGORIES.values()):
            self.assertLessEqual(max(len(ky), len(en)), 40)
            self.assertTrue(en.isascii())
            self.assertFalse(any('а' <= c <= 'я' for c in en.lower()))

    def test_label_follows_the_language(self):
        graphs = ProblemType.objects.get(name='Графы')
        for language, name in NAMES.items():
            with translation.override(language):
                self.assertEqual(graphs.label, name)
        with translation.override('en'):
            self.assertEqual(ProblemGroup.objects.get(name='training').label, 'Training problems')
        with translation.override('ky'):
            self.assertEqual(ProblemGroup.objects.get(name='olympiad').label, 'Мелдештик маселелер')

    def test_without_a_translation_the_name_stays_russian(self):
        new = ProblemType.objects.create(name='Потоки', full_name='Потоки в сетях')
        for language in ('ru', 'ky', 'en'):
            with translation.override(language):
                self.assertEqual(new.label, 'Потоки в сетях')
        new.full_name_en = 'Network flows'
        with translation.override('en'):
            self.assertEqual(new.label, 'Network flows')
        with translation.override('ky'):
            self.assertEqual(new.label, 'Потоки в сетях')
            self.assertEqual(taxon_label('', 'key'), 'key')

    def test_migration_keeps_names_typed_in_the_admin(self):
        ProblemType.objects.filter(name='Графы').update(full_name_ky='Өз аталышы', full_name_en='')
        migration.fill(apps, None)
        graphs = ProblemType.objects.get(name='Графы')
        self.assertEqual((graphs.full_name_ky, graphs.full_name_en), ('Өз аталышы', 'Graphs'))


@override_settings(LANGUAGE_CODE='ru')
class TopicPagesTest(TestCase):
    fixtures = ['language_small.json']

    def setUp(self):
        Language.objects.get_or_create(key='PY3', defaults={'name': 'Python 3', 'common_name': 'Python'})
        group = ProblemGroup.objects.get(name='training')
        self.problem = create_problem('lang1', name='Острова', is_public=True, types=('Графы',), group=group)
        self.graphs = ProblemType.objects.get(name='Графы')
        self.user = create_user(username='topic_lang')

    def test_problem_list_rows_and_filter(self):
        for language, name in NAMES.items():
            page = client_in(language).get(reverse('problem_list')).content.decode()
            self.assertIn('?type=%d">%s</a>' % (self.graphs.id, name), page)
            options = page.split('id="types"', 1)[1].split('</select>', 1)[0]
            self.assertIn(name, options)
        page = client_in('en').get(reverse('problem_list')).content.decode()
        self.assertIn('Training problems', page.split('id="category"', 1)[1].split('</select>', 1)[0])
        self.assertNotIn('Графы', page)

    def test_filter_is_sorted_in_the_language_of_the_page(self):
        for language in ('ru', 'en'):
            with translation.override(language):
                response = client_in(language).get(reverse('problem_list'))
                labels = [kind.label for kind in response.context['problem_types']]
                self.assertEqual(labels, sorted(labels, key=str.lower))

    def test_problem_page(self):
        for language, name in NAMES.items():
            self.assertContains(client_in(language).get(reverse('problem_detail', args=('lang1',))), name)
        self.assertNotContains(client_in('ky').get(reverse('problem_detail', args=('lang1',))), 'Графы')

    def test_profile_topics_and_solved_problems(self):
        Submission.objects.create(user=self.user.profile, problem=self.problem, language=Language.get_python3(),
                                  status='D', result='AC', case_points=1, case_total=1, points=1)
        self.user.profile.calculate_points()
        for language, name in NAMES.items():
            self.assertContains(client_in(language, self.user).get(reverse('user_page', args=('topic_lang',))),
                                name)
        solved = client_in('en').get(reverse('user_problems', args=('topic_lang',)))
        self.assertContains(solved, 'Training problems')
        self.assertContains(client_in('ky').get(reverse('user_problems', args=('topic_lang',))),
                            'Машыгуу маселелери')

    def test_teacher_form_topics(self):
        from judge.views.teacher_problems import topic_choices
        for language, name in NAMES.items():
            with translation.override(language):
                self.assertIn(('Графы', name), topic_choices())

    def test_contest_problem_list(self):
        now = timezone.now()
        contest = create_contest(key='tlang', start_time=now - timezone.timedelta(hours=1),
                                 end_time=now + timezone.timedelta(hours=1), is_visible=True)
        create_contest_problem(contest=contest, problem=self.problem)
        self.user.profile.current_contest = create_contest_participation(contest=contest, user=self.user.profile)
        self.user.profile.save()
        page = client_in('en', self.user).get(reverse('problem_list'))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'Training problems')


@override_settings(LANGUAGE_CODE='ru')
class TopicAdminTest(TestCase):
    def test_admin_edits_both_names(self):
        admin = create_user(username='topic_admin', is_superuser=True, is_staff=True)
        client = client_in('ru', admin)
        graphs = ProblemType.objects.get(name='Графы')
        self.assertContains(client.get(reverse('admin:judge_problemtype_changelist')), 'Graphs')
        form = client.get(reverse('admin:judge_problemtype_change', args=(graphs.id,)))
        self.assertContains(form, 'name="full_name_ky"')
        self.assertContains(form, 'name="full_name_en"')
        response = client.post(reverse('admin:judge_problemtype_change', args=(graphs.id,)), {
            'name': graphs.name, 'full_name': graphs.full_name, 'full_name_ky': 'Графтар',
            'full_name_en': 'Graph theory', 'problems': [],
        })
        self.assertEqual(response.status_code, 302)
        with translation.override('en'):
            self.assertEqual(ProblemType.objects.get(name='Графы').label, 'Graph theory')
        group = ProblemGroup.objects.get(name='olympiad')
        self.assertContains(client.get(reverse('admin:judge_problemgroup_change', args=(group.id,))),
                            'Contest problems')
