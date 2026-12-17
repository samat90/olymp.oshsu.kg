from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from judge.models import BlogPost
from judge.models.tests.util import create_user


class BlogAuthorNameTests(TestCase):
    """News posts show their authors by surname and name; the login only when the profile has no name."""

    @classmethod
    def setUpTestData(cls):
        cls.named = create_user(username='samat1', first_name='Самат Эркинович', last_name='Карабаев')
        cls.named.profile.is_developer = True
        cls.named.profile.save()
        cls.unnamed = create_user(username='editor2')
        cls.post = BlogPost.objects.create(title='Новость', slug='news', visible=True, content='Текст новости',
                                           summary='Кратко', publish_on=timezone.now() - timezone.timedelta(days=1))
        cls.post.authors.add(cls.named.profile, cls.unnamed.profile)

    def setUp(self):
        cache.clear()

    def assert_authors(self, response):
        self.assertEqual(response.status_code, 200)
        text = response.content.decode()
        start = text.index('class="post-authors"')
        authors = text[start:start + 800]
        self.assertIn('title="samat1">Карабаев Самат</a>', text)
        self.assertIn('>editor2</a>', text)
        self.assertNotIn('>samat1</a>', authors)
        self.assertNotIn('Эркинович', text)
        # The mark next to the name stays.
        self.assertIn('developer-mark', authors)

    def test_home_page(self):
        self.assert_authors(self.client.get(reverse('home')))

    def test_post_list(self):
        self.assert_authors(self.client.get(reverse('blog_post_list')))

    def test_post_page(self):
        self.assert_authors(self.client.get(reverse('blog_post', args=[self.post.id, self.post.slug])))

    def test_feeds(self):
        for name in ('blog_rss', 'blog_atom'):
            text = self.client.get(reverse(name)).content.decode()
            self.assertIn('Карабаев Самат, editor2', text, msg=name)
            self.assertNotIn('Эркинович', text, msg=name)
