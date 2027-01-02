from functools import partial

from django.conf import settings
from django.contrib.auth.context_processors import PermWrapper
from django.contrib.sites.shortcuts import get_current_site
from django.utils.functional import SimpleLazyObject, new_method_proxy
from django.utils.translation import gettext, gettext_noop

from judge.utils.caniuse import CanIUse, SUPPORT
from .models import NavigationBar, Profile


class FixedSimpleLazyObject(SimpleLazyObject):
    if not hasattr(SimpleLazyObject, '__iter__'):
        __iter__ = new_method_proxy(iter)


def get_resource(request):
    use_https = settings.DMOJ_SSL
    if use_https == 1:
        scheme = 'https' if request.is_secure() else 'http'
    elif use_https > 1:
        scheme = 'https'
    else:
        scheme = 'http'
    return {
        'INLINE_JQUERY': settings.INLINE_JQUERY,
        'INLINE_FONTAWESOME': settings.INLINE_FONTAWESOME,
        'JQUERY_JS': settings.JQUERY_JS,
        'FONTAWESOME_CSS': settings.FONTAWESOME_CSS,
        'DMOJ_SCHEME': scheme,
        'DMOJ_CANONICAL': settings.DMOJ_CANONICAL,
        'DMOJ_SELECT2_THEME': settings.DMOJ_SELECT2_THEME,
    }


def get_profile(request):
    if request.user.is_authenticated:
        return Profile.objects.get_or_create(user=request.user)[0]
    return None


def comet_location(request):
    if request.is_secure():
        websocket = getattr(settings, 'EVENT_DAEMON_GET_SSL', settings.EVENT_DAEMON_GET)
        poll = getattr(settings, 'EVENT_DAEMON_POLL_SSL', settings.EVENT_DAEMON_POLL)
    else:
        websocket = settings.EVENT_DAEMON_GET
        poll = settings.EVENT_DAEMON_POLL
    return {'EVENT_DAEMON_LOCATION': websocket,
            'EVENT_DAEMON_POLL_LOCATION': poll}


def __nav_tab(path):
    from django.db import connection
    if connection.vendor == 'mysql':
        result = list(NavigationBar.objects.extra(where=['%s REGEXP BINARY regex'], params=[path])[:1])
    else:
        import re
        result = []
        for nav in NavigationBar.objects.all():
            try:
                if re.search(nav.regex, path):
                    result = [nav]
                    break
            except re.error:
                continue
    return result[0].get_ancestors(include_self=True).values_list('key', flat=True) if result else []


def general_info(request):
    path = request.get_full_path()
    return {
        'nav_tab': FixedSimpleLazyObject(partial(__nav_tab, request.path)),
        'nav_bar': NavigationBar.objects.all(),
        'LOGIN_RETURN_PATH': '' if path.startswith('/accounts/') else path,
        'REGISTRATION_OPEN': settings.REGISTRATION_OPEN,
        'perms': PermWrapper(request.user),
        'HAS_WEBAUTHN': bool(settings.WEBAUTHN_RP_ID),
    }


def site(request):
    return {'site': get_current_site(request)}


def misc_config(request):
    return {'misc_config': request.misc_config}


# The long site name set on the server, translated in the tab title of English and Kyrgyz pages.
SITE_LONG_NAMES = (gettext_noop('OshSU Olymp — Олимпиады по программированию ОшГУ'),)


def site_name(request):
    return {'SITE_NAME': settings.SITE_NAME,
            'SITE_LONG_NAME': gettext(settings.SITE_LONG_NAME) if settings.SITE_LONG_NAME else '',
            'SITE_ADMIN_EMAIL': settings.SITE_ADMIN_EMAIL}


# Folders under resources/ that are copies of outside libraries: they change only with the library itself.
_STATIC_VERSION_SKIP = {'libs', 'ace', 'icons', 'select2', 'admin'}


def _own_static_paths(root):
    """Every CSS and JS file of the site's own under `root`: the files at the top and everything in its folders
    (notifications, messages, contest rules, editor, quiz and the rest), apart from the outside libraries."""
    import os
    paths = []
    for name in os.listdir(root):
        path = os.path.join(root, name)
        if os.path.isfile(path):
            if name.endswith(('.css', '.js')):
                paths.append(path)
        elif os.path.isdir(path) and name not in _STATIC_VERSION_SKIP:
            for folder, _dirs, files in os.walk(path):
                paths += [os.path.join(folder, f) for f in files if f.endswith(('.css', '.js'))]
    return paths


def _compute_static_version():
    """OshSU: cache-buster for our CSS/JS (?v=). nginx serves static with max-age=30d.
    The newest mtime among the site's own styles and scripts, read once per process: collectstatic
    touches only changed files, and a restart after each deploy picks the new value up. A folder that
    was left out of this list once kept its old styles in browsers for a month, so all of them count."""
    import os
    newest = 0
    for root in (settings.STATIC_ROOT, os.path.join(settings.BASE_DIR, 'sass_processed'),
                 os.path.join(settings.BASE_DIR, 'resources')):
        if not root or not os.path.isdir(root):
            continue
        for path in _own_static_paths(root):
            newest = max(newest, int(os.path.getmtime(path)))
    return str(newest)


_STATIC_VERSION = _compute_static_version()


def site_theme(request):
    # Middleware populating `profile` may not have loaded at this point if we're called from an error context.
    if hasattr(request.user, 'profile'):
        site_theme = request.profile.site_theme
        preferred_css = settings.DMOJ_THEME_CSS.get(site_theme)
    else:
        site_theme = 'auto'
        preferred_css = None
    return {
        'DARK_STYLE_CSS': settings.DMOJ_THEME_CSS['dark'],
        'LIGHT_STYLE_CSS': settings.DMOJ_THEME_CSS['light'],
        'PREFERRED_STYLE_CSS': preferred_css,
        'SITE_THEME_NAME': site_theme,
        'STATIC_VERSION': _STATIC_VERSION,
    }


def math_setting(request):
    # Parsing the user agent costs a little on every page; only the automatic engine choice needs it.
    caniuse = SimpleLazyObject(lambda: CanIUse(request.headers.get('user-agent', '')))

    # Middleware populating `profile` may not have loaded at this point if we're called from an error context.
    if hasattr(request.user, 'profile'):
        engine = request.profile.math_engine
    else:
        engine = settings.MATHOID_DEFAULT_TYPE
    if engine == 'auto':
        engine = 'mml' if bool(settings.MATHOID_URL) and caniuse.mathml == SUPPORT else 'jax'
    return {'MATH_ENGINE': engine, 'REQUIRE_JAX': engine == 'jax', 'caniuse': caniuse}


def teacher_request_news(request):
    """A decision on the user's teacher request that they have not seen yet (looked up only when shown)."""
    def news():
        if not request.user.is_authenticated:
            return None
        from judge.utils.teacher_request import news
        return news(request.profile)
    return {'teacher_request_news': news}


def notifications(request):
    from judge.utils.notifications import badge
    from judge.utils.webpush import public_key
    return {'notification_badge': partial(badge, request), 'push_public_key': public_key}


def anticheat(request):
    from judge.views.anticheat import anticheat_state
    return {'anticheat_config': partial(anticheat_state, request)}


def new_year(request):
    from judge.utils.fireworks import context as fireworks
    from judge.utils.new_year import context
    return {**context(request), **fireworks(request)}


def page_description(request):
    from judge.utils.seo import page_description as describe
    return describe(request)
