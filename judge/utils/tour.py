"""The site tour: short hints over the menu, shown once to everybody (guests too) after a site update.

Signed-in users are marked in Profile.tour_version, guests in the browser (localStorage). Raising VERSION shows
the tour once more to everybody. «Формы» are not in it: they are not for everybody.
"""
from django.middleware.csrf import get_token
from django.urls import reverse
from django.utils.translation import gettext as _

from judge.utils import study

VERSION = 1
# False: only ?tour=1 shows it (to check a new tour on the live site before everybody gets it).
AUTO = True

# Pages that the tour would get in the way of: the compiler, games and quizzes being played, forms being filled in,
# sign-in and registration, the admin.
QUIET_PREFIXES = ('/compiler', '/sandbox', '/runner', '/quiz/g/', '/games/', '/f/', '/accounts/', '/edit/')


def _link(path):
    return 'a[href="%s"]' % path


def _steps(request):
    """(key, selectors in the desktop menu, selectors on phones, hint); the title is the label the menu shows."""
    steps = [
        ('problems', ['#nav-list ' + _link('/problems/')], ['#bottom-nav ' + _link('/problems/')],
         _('Решайте и отправляйте код, проверка сразу.')),
        ('contests', ['#nav-list ' + _link('/olympiads/')], ['#bottom-nav ' + _link('/olympiads/')],
         _('Открытые соревнования каждый месяц и тренировки.')),
        ('compiler', ['#nav-list ' + _link('/compiler/')], ['#bottom-nav ' + _link('/compiler/')],
         _('Пишите и запускайте код прямо в браузере.')),
        ('typing', ['#nav-list ' + _link('/typing/')], ['#nav-strip ' + _link('/typing/')],
         _('Учитесь печатать вслепую.')),
        ('quiz', ['#nav-list ' + _link('/quiz/')], ['#nav-strip ' + _link('/quiz/')],
         _('Играйте, соревнуйтесь с классом, создавайте свои викторины.')),
        ('courses', ['#nav-list ' + _link('/courses/')], ['#nav-strip ' + _link('/courses/')],
         _('Курсы с сертификатами, задача дня и достижения.')),
    ]
    if not study.disabled_note('games') or study.is_study_admin(request.user):
        steps.append(('games', ['#nav-list ' + _link('/games/')], ['#nav-strip ' + _link('/games/')],
                      _('Игры, в которых учатся программировать.')))
    if request.user.is_authenticated:
        from judge.views.hosting.student import menu_visible
        if menu_visible(request):
            steps.append(('projects', ['#user-links ' + _link(reverse('user_page'))], ['#bn-me'],
                          _('Разместите свой сайт с GitHub: «Мои проекты» в меню профиля.')))
    return steps


def is_due(request):
    """Whether this page offers the tour; for a guest the browser still checks that it was not shown already."""
    if request is None or request.method != 'GET':
        return False
    if request.GET.get('tour') == '1':
        return True
    if not AUTO:
        return False
    path = request.path
    if path.startswith(QUIET_PREFIXES) or path.startswith(reverse('admin:index')) or study.in_contest(request):
        return False
    user = getattr(request, 'user', None)
    if user is None or not user.is_authenticated:
        return True
    if getattr(user, 'is_impersonate', False):
        return False
    profile = getattr(request, 'profile', None)
    return profile is not None and profile.tour_version < VERSION


def data(request):
    """What resources/tour.js needs, or None when the page shows no tour."""
    if not is_due(request):
        return None
    user = request.user
    return {
        'version': VERSION,
        'guest': not user.is_authenticated,
        'force': request.GET.get('tour') == '1',
        'done': reverse('site_tour_done'),
        'csrf': get_token(request),
        'labels': {'next': _('Далее'), 'back': _('Назад'), 'skip': _('Пропустить'), 'done': _('Готово'),
                   'projects': _('Мои проекты')},
        'steps': [{'key': key, 'wide': wide, 'phone': phone, 'text': text}
                  for key, wide, phone, text in _steps(request)],
    }


def mark_done(profile):
    if profile.tour_version < VERSION:
        type(profile).objects.filter(pk=profile.pk).update(tour_version=VERSION)
        profile.tour_version = VERSION
