import itertools
import json
from urllib.parse import quote

from jinja2 import pass_context
from jinja2.ext import Extension
from mptt.utils import get_cached_trees
from statici18n.templatetags.statici18n import inlinei18n

from judge.highlight_code import highlight_code
from judge.user_translations import gettext
from judge.utils.event_detail import event_detail
from judge.utils.quiz_i18n import js_catalog as quiz_js_catalog
from . import (camo, datetime, filesize, format, gravatar, language, markdown, rating, reference, render, social,
               spaceless, submission, timedelta)
from . import registry

registry.function('str', str)


@registry.filter
def quiz_type(code):
    """Question type name in the current language; tests keep only the code of each question."""
    from judge.models import QuizQuestion
    return str(dict(QuizQuestion.TYPES).get(code, code))


@registry.function
@pass_context
def profile_name_visible(context, profile):
    """The real name is shown where the profile owner made it public, or to those who see private data."""
    from judge.utils import profile_card
    request = context.get('request')
    return profile_card.is_public(profile, 'name') or \
        profile_card.can_see_private(getattr(request, 'user', None), profile)


registry.filter('str', str)
registry.filter('event_detail', event_detail)
registry.filter('json', json.dumps)
registry.filter('highlight', highlight_code)
registry.filter('urlquote', quote)
registry.filter('roundfloat', round)
registry.function('inlinei18n', inlinei18n)
registry.function('mptt_tree', get_cached_trees)
registry.function('user_trans', gettext)
registry.function('quiz_js_catalog', quiz_js_catalog)


@registry.function
def counter(start=1):
    return itertools.count(start).__next__


@registry.function
def daily_context(request):
    from judge.views.daily import daily_context as build
    return build(request)


@registry.function
def problem_hints(request, problem):
    from judge.utils.hints import block
    return block(request, problem)


@registry.function
def achievement_popups(request):
    from judge.views.achievements import popups
    return popups(request)


class DMOJExtension(Extension):
    def __init__(self, env):
        super(DMOJExtension, self).__init__(env)
        env.globals.update(registry.globals)
        env.filters.update(registry.filters)
        env.tests.update(registry.tests)
