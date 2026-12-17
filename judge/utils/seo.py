"""What search engines read about a page: its description, and the sections listed in the sitemap."""
import re

from django.utils.html import strip_tags
from django.utils.text import Truncator
from django.utils.translation import gettext_lazy as _

DESCRIPTION_LENGTH = 160

# Pages that have no text of their own to describe them, by the name of their address.
PAGE_DESCRIPTIONS = {
    'olympiads': _('Соревнования ОшГУ по программированию: открытые туры каждый месяц, тренировки '
                   'и результаты прошедших туров.'),
    'contest_list': _('Соревнования по программированию на OshSU Olymp: идущие, будущие и прошедшие, '
                      'с таблицами результатов.'),
    'problem_list': _('Архив задач по программированию с автоматической проверкой решений на C++, Python, Java, '
                      'C# и других языках.'),
    'course_catalog': _('Курсы по программированию и информатике: C++, Python, C#, Go и школьная информатика '
                        'с проверкой заданий.'),
    'exam_home': _('Тесты по программированию и информатике с автоматической проверкой.'),
    'quiz_catalog': _('Викторины по программированию и информатике: игра с классом или самостоятельно.'),
    'typing': _('Тренажёр слепой печати: уроки, проверка скорости и таблица рекордов.'),
    'workspace': _('Онлайн-компилятор: код на C++, Python, Java, C# и других языках запускается прямо в браузере.'),
    'daily_problem': _('Задача дня: каждый день новая задача по программированию.'),
    'user_list': _('Рейтинг участников OshSU Olymp.'),
    'organization_list': _('Школы, вузы и организации участников OshSU Olymp.'),
}

_MARKUP = re.compile(r'[#*_`>\[\]~|$\\]+|\(https?://[^)]*\)')
_SPACES = re.compile(r'\s+')


def plain_description(text):
    """A short plain-text description from a Markdown or HTML text, for the description tag."""
    text = _SPACES.sub(' ', _MARKUP.sub(' ', strip_tags(text or ''))).strip()
    return Truncator(text).chars(DESCRIPTION_LENGTH)


def page_description(request):
    match = getattr(request, 'resolver_match', None)
    description = PAGE_DESCRIPTIONS.get(match.url_name) if match is not None else None
    return {'page_meta_description': description or ''}
