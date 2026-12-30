"""The flashcards section is gone: its pages, menu item, homework tasks, achievements and tables."""
from django.db import connection
from django.test import Client, TestCase, override_settings

from judge.models import HomeworkItem, NavigationBar
from judge.models.tests.util import create_user
from judge.utils import achievements


@override_settings(LANGUAGE_CODE='ru')
class NoCardsTests(TestCase):
    def test_pages_are_gone(self):
        client = Client()
        client.force_login(create_user(username='stud'))
        for path in ('/cards/', '/cards/my/', '/cards/new/', '/cards/abc12345/', '/cards/abc12345/learn/'):
            self.assertEqual(client.get(path).status_code, 404, path)
        self.assertNotContains(client.get('/'), '/cards/')

    def test_menu_has_no_item(self):
        self.assertFalse(NavigationBar.objects.filter(key='cards').exists())
        self.assertFalse(NavigationBar.objects.filter(path__startswith='/cards').exists())
        self.assertNotIn('cards', NavigationBar.objects.get(key='learn').regex)

    def test_achievements_and_homework_kinds(self):
        self.assertFalse([a.key for a in achievements.ACHIEVEMENTS if a.key.startswith('cards')])
        self.assertNotIn('deck', dict(HomeworkItem.KINDS))

    def test_tables_are_gone(self):
        tables = connection.introspection.table_names()
        self.assertFalse([name for name in tables if name.startswith(('judge_deck', 'judge_card'))])
        columns = [column.name for column in
                   connection.introspection.get_table_description(connection.cursor(), 'judge_homeworkitem')]
        for name in ('deck_id', 'first_only', 'min_questions'):
            self.assertNotIn(name, columns)
