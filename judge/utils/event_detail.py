import re

from django.utils.translation import gettext

# The browser writes these notes in Russian; they are shown in the reader's language.
AWAY = re.compile(r'^отсутствовал (\d+) с$')
PASTE = re.compile(r'^вставлено (\d+) символов$')


def event_detail(text):
    text = text or ''
    match = AWAY.match(text)
    if match:
        return gettext('отсутствовал %(seconds)s с') % {'seconds': match.group(1)}
    match = PASTE.match(text)
    if match:
        return gettext('вставлено %(count)s символов') % {'count': match.group(1)}
    return text
