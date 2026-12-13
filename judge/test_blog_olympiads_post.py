from importlib import import_module
from types import SimpleNamespace

from django.apps import apps
from django.db import connection
from django.test import Client, TestCase
from django.urls import reverse

from judge.models import BlogPost
from judge.models.tests.util import create_user

migration = import_module('judge.migrations.0223_blog_olympiads_post')


def run_forward():
    migration.forward(apps, SimpleNamespace(connection=connection))


class OlympiadsPostTests(TestCase):
    def setUp(self):
        # The test database is built by running the migrations, so the post is already there.
        BlogPost.objects.filter(slug=migration.SLUG).delete()

    def test_post_is_created_once_with_author(self):
        author = create_user(username='samat1').profile
        run_forward()
        run_forward()
        posts = BlogPost.objects.filter(slug=migration.SLUG)
        self.assertEqual(posts.count(), 1)
        post = posts.get()
        self.assertTrue(post.visible)
        self.assertFalse(post.sticky)
        self.assertEqual(post.title, migration.TITLE)
        self.assertEqual(list(post.authors.all()), [author])
        self.assertIn('14 числа с 18:00 до 21:00', post.content)
        self.assertIn('/contest/monthly202612', post.content)

    def test_existing_post_is_left_alone(self):
        BlogPost.objects.create(slug=migration.SLUG, title='Исправлено вручную', visible=False,
                                publish_on='2026-12-13T00:00:00Z', content='x', summary='x')
        run_forward()
        post = BlogPost.objects.get(slug=migration.SLUG)
        self.assertEqual(post.title, 'Исправлено вручную')
        self.assertFalse(post.visible)

    def test_post_page_and_home_page_show_it(self):
        create_user(username='samat1')
        run_forward()
        post = BlogPost.objects.get(slug=migration.SLUG)
        client = Client()
        page = client.get(reverse('blog_post', args=(post.id, post.slug)))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'Тренировки')
        home = client.get(reverse('home'))
        self.assertEqual(home.status_code, 200)
        self.assertContains(home, migration.TITLE)

    def test_links_in_post_lead_to_real_pages(self):
        for url in ('/olympiads/', '/problems/'):
            self.assertEqual(Client().get(url).status_code, 200, url)
