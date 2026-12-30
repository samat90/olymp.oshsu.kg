"""The section «Формы» (it was «Тесты» until December 2026): its addresses, the old ones that still lead to it,
its name in the three languages, the menu and the QR code."""
import json

from django.test import Client, TestCase, override_settings
from django.urls import reverse

from judge.models import NavigationBar, QuizQuestion as Q
from judge.test_exams import add, logged, make_exam, teacher


@override_settings(LANGUAGE_CODE='ru')
class FormsAddressTest(TestCase):
    def setUp(self):
        self.teacher = teacher('formsteacher')
        self.exam = make_exam(self.teacher, guests=True)
        add(self.exam.pool, Q.SINGLE, [('Да', True), ('Нет', False)])

    def test_new_addresses(self):
        self.assertEqual(reverse('exam_home'), '/forms/')
        self.assertEqual(reverse('exam_dashboard', args=[self.exam.key]), '/forms/%s/' % self.exam.key)
        self.assertEqual(reverse('exam_start', args=[self.exam.code]), '/f/%s/' % self.exam.code)

    def test_old_pages_lead_to_the_new_ones(self):
        client = Client()
        page = client.get('/tests/')
        self.assertEqual(page.status_code, 301)
        self.assertEqual(page['Location'], '/forms/')
        page = logged(self.teacher).get('/tests/%s/answers/?tab=review' % self.exam.key)
        self.assertEqual(page.status_code, 301)
        self.assertEqual(page['Location'], '/forms/%s/answers/?tab=review' % self.exam.key)
        page = client.get('/t/%s/' % self.exam.code)
        self.assertEqual(page.status_code, 301)
        self.assertEqual(page['Location'], '/f/%s/' % self.exam.code)
        self.assertEqual(client.get('/t/%s/' % self.exam.code, follow=True).status_code, 200)
        self.assertEqual(client.get('/t/', follow=True).redirect_chain[-1][0], '/forms/')

    def test_old_qr_codes_still_work(self):
        page = Client().get('/t/%s/qr.svg' % self.exam.code, follow=True)
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page['Content-Type'], 'image/svg+xml')

    def test_a_form_sent_to_an_old_address_keeps_its_method(self):
        client = Client(enforce_csrf_checks=True)
        page = client.post('/t/%s/answer/' % self.exam.code, json.dumps({'index': 0, 'value': 1}),
                           content_type='application/json')
        self.assertEqual(page.status_code, 307)
        self.assertEqual(page['Location'], '/f/%s/answer/' % self.exam.code)
        page = logged(self.teacher).post('/tests/%s/toggle/' % self.exam.key)
        self.assertEqual(page.status_code, 307)
        self.assertEqual(page['Location'], '/forms/%s/toggle/' % self.exam.key)

    def test_the_menu_item(self):
        item = NavigationBar.objects.filter(key='tests').first()
        if item is None:
            self.skipTest('no «Learning» menu in this database')
        self.assertEqual((item.path, item.label), ('/forms/', 'Forms'))
        self.assertRegex('/forms/', item.regex)
        self.assertRegex('/t/ABCDEF/', item.regex)
        self.assertRegex('/forms/', item.parent.regex)


class FormsNameTest(TestCase):
    def setUp(self):
        self.teacher = teacher('formsnames')
        self.exam = make_exam(self.teacher)

    def test_the_name_in_every_language(self):
        for language, name, mine in (('ru', 'Формы', 'Мои формы'), ('ky', 'Формалар', 'Менин формаларым'),
                                     ('en', 'Forms', 'My forms')):
            with override_settings(LANGUAGE_CODE=language):
                client = logged(self.teacher)
                client.cookies['django_language'] = language
                page = client.get(reverse('exam_home'), HTTP_ACCEPT_LANGUAGE=language)
                self.assertContains(page, name)
                self.assertContains(page, mine)
                self.assertNotContains(page, 'Мои тесты')

    @override_settings(LANGUAGE_CODE='ru')
    def test_teacher_pages_say_form(self):
        client = logged(self.teacher)
        self.assertContains(client.get(reverse('exam_home')), 'Пустая форма')
        page = client.get(reverse('exam_dashboard', args=[self.exam.key]))
        self.assertContains(page, 'Мои формы')
        self.assertContains(page, 'QR-код формы')


class FormsLinksTest(TestCase):
    def test_links_written_by_hand_move_to_the_new_addresses(self):
        from importlib import import_module
        new_links = import_module('judge.migrations.0268_forms_section').new_links
        self.assertEqual(new_links('[тест](/t/123456/) и [раздел](/tests/)'), '[тест](/f/123456/) и [раздел](/forms/)')
        self.assertEqual(new_links('https://olymp.oshsu.kg/t/ABC123/'), 'https://olymp.oshsu.kg/f/ABC123/')
        self.assertEqual(new_links('<a href="/tests/k/answers/">'), '<a href="/forms/k/answers/">')
        for text in ('https://example.com/t/123456/', 'см. /t/123456/', 'http://olymp.oshsu.kg/contests/'):
            self.assertEqual(new_links(text), text)
