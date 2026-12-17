from django.contrib.auth.models import User
from django.contrib.sitemaps import Sitemap
from django.urls import reverse
from django.utils import timezone

from django.db.models import Count, Q

from judge.models import BlogPost, Contest, Course, Organization, Problem, Solution


class ProblemSitemap(Sitemap):
    changefreq = 'weekly'
    priority = 0.8

    def items(self):
        return Problem.get_public_problems().order_by('code').values_list('code')

    def location(self, obj):
        return reverse('problem_detail', args=obj)


class UserSitemap(Sitemap):
    changefreq = 'weekly'
    priority = 0.5

    def items(self):
        # Only people who solved something: an empty profile tells a search engine nothing.
        return (User.objects.filter(profile__is_unlisted=False, profile__problem_count__gt=0)
                .order_by('username').values_list('username'))

    def location(self, obj):
        return reverse('user_page', args=obj)


class ContestSitemap(Sitemap):
    changefreq = 'hourly'
    priority = 0.7

    def items(self):
        return Contest.objects.filter(is_visible=True, is_private=False,
                                      is_organization_private=False).order_by('key').values_list('key')

    def location(self, obj):
        return reverse('contest_view', args=obj)


class OrganizationSitemap(Sitemap):
    changefreq = 'weekly'
    priority = 0.5

    def items(self):
        # Schools and universities from the list appear once someone of theirs is on the site.
        return (Organization.objects.annotate(member_count=Count('member'))
                .filter(Q(kind='') | Q(member_count__gt=0)).order_by('id').values_list('id', 'slug'))

    def location(self, obj):
        return reverse('organization_home', args=obj)


class BlogPostSitemap(Sitemap):
    changefreq = 'hourly'
    priority = 0.7

    def items(self):
        return (BlogPost.objects.filter(visible=True, publish_on__lte=timezone.now())
                .order_by('id').values_list('id', 'slug'))

    def location(self, obj):
        return reverse('blog_post', args=obj)


class SolutionSitemap(Sitemap):
    changefreq = 'weekly'
    priority = 0.8

    def items(self):
        return (Solution.objects.filter(is_public=True, publish_on__lte=timezone.now(),
                                        problem__in=Problem.get_public_problems())
                .order_by('problem__code').values_list('problem__code'))

    def location(self, obj):
        return reverse('problem_editorial', args=obj)


class CourseSitemap(Sitemap):
    changefreq = 'weekly'
    priority = 0.8

    def items(self):
        return (Course.objects.filter(access=Course.PUBLIC, status=Course.PUBLISHED, is_hidden=False, is_deleted=False)
                .order_by('key').values_list('key'))

    def location(self, obj):
        return reverse('course_detail', args=obj)


class QuizSitemap(Sitemap):
    changefreq = 'weekly'
    priority = 0.5

    def items(self):
        from judge.views.quiz import visible_quizzes
        return visible_quizzes().order_by('key').values_list('key')

    def location(self, obj):
        return reverse('quiz_detail', args=obj)


class HomePageSitemap(Sitemap):
    priority = 1.0
    changefreq = 'hourly'

    def items(self):
        return ['home']

    def location(self, obj):
        return reverse(obj)


class UrlSitemap(Sitemap):
    def __init__(self, pages):
        self.pages = pages

    def items(self):
        return self.pages

    def location(self, obj):
        return obj['location'] if isinstance(obj, dict) else obj

    def priority(self, obj):
        return obj.get('priority', 0.5) if isinstance(obj, dict) else 0.5

    def changefreq(self, obj):
        return obj.get('changefreq', 'daily') if isinstance(obj, dict) else 'daily'


sitemaps = {
    'home': HomePageSitemap,
    'pages': UrlSitemap([
        {'location': '/olympiads/', 'priority': 0.9, 'changefreq': 'daily'},
        {'location': '/problems/', 'priority': 0.9, 'changefreq': 'daily'},
        {'location': '/courses/', 'priority': 0.9, 'changefreq': 'weekly'},
        {'location': '/tests/', 'priority': 0.7, 'changefreq': 'weekly'},
        {'location': '/quiz/', 'priority': 0.7, 'changefreq': 'daily'},
        {'location': '/daily/', 'priority': 0.7, 'changefreq': 'daily'},
        {'location': '/typing/', 'priority': 0.6, 'changefreq': 'monthly'},
        {'location': '/compiler/', 'priority': 0.6, 'changefreq': 'monthly'},
        {'location': '/contests/', 'priority': 0.6, 'changefreq': 'daily'},
        {'location': '/about/', 'priority': 0.5, 'changefreq': 'monthly'},
        {'location': '/guide/', 'priority': 0.4, 'changefreq': 'monthly'},
    ]),
    'problem': ProblemSitemap,
    'solutions': SolutionSitemap,
    'course': CourseSitemap,
    'quiz': QuizSitemap,
    'blog': BlogPostSitemap,
    'contest': ContestSitemap,
    'organization': OrganizationSitemap,
    'user': UserSitemap,
}
