"""The ORT question bank edited on the site: who may, what a good question is, saving and bulk actions.

Nothing is removed from the database: a deleted question is only marked, so finished tests keep showing it,
and every change made here stops load_ort from rewriting the row.
"""
import secrets

from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext as _

from judge.models import OrtPassage, OrtQuestion, OrtSection
from judge.models.ort import ORT_LANGUAGES

MIN_OPTIONS, MAX_OPTIONS = 2, 6
TEXT_MAX = 3000
OPTION_MAX = 500
TOPIC_MAX = 60
EXPLANATION_MAX = 3000
PASSAGE_TITLE_MAX = 200
PASSAGE_MAX = 20000
CONTENT_FIELDS = ('section', 'language', 'topic', 'passage_id', 'text', 'options', 'correct', 'explanation')
ACTIONS = ('verify', 'unverify', 'hide', 'show', 'delete', 'restore')


class BankError(Exception):
    pass


def is_admin(user):
    return user.is_authenticated and \
        (user.is_superuser or (user.is_staff and user.has_perm('judge.change_ortquestion')))


def can_manage(user):
    """Administrators and teachers keep the bank together."""
    return user.is_authenticated and (is_admin(user) or user.profile.has_teacher_right('ort'))


def can_delete(user, row):
    """A teacher removes only what they added; everybody else's wrong questions can be hidden."""
    return is_admin(user) or (row.author_id is not None and row.author_id == user.profile.id)


def clean_text(value, limit, name, required=True):
    value = str(value or '').replace('\r\n', '\n').replace('\x00', '').strip()
    if required and not value:
        raise BankError(_('Заполните поле «%s».') % name)
    if len(value) > limit:
        raise BankError(_('Поле «%(name)s» длиннее %(limit)d символов.') % {'name': name, 'limit': limit})
    return value


def clean_question(data):
    """Fields of a question from the form or a row of an import file. `data['options']` may have blank places;
    `data['correct']` is a place in that list."""
    section = OrtSection.objects.filter(key=data.get('section'), is_deleted=False).first()
    if section is None:
        raise BankError(_('Выберите раздел.'))
    language = data.get('language')
    if language not in dict(ORT_LANGUAGES):
        raise BankError(_('Выберите язык вопроса.'))
    raw = [clean_text(value, OPTION_MAX, _('Вариант ответа'), required=False) for value in data.get('options', [])]
    options = [value for value in raw if value]
    if not MIN_OPTIONS <= len(options) <= MAX_OPTIONS:
        raise BankError(_('Нужно от %(low)d до %(high)d вариантов ответа.') %
                        {'low': MIN_OPTIONS, 'high': MAX_OPTIONS})
    if len(set(options)) != len(options):
        raise BankError(_('Варианты ответа не должны повторяться.'))
    correct = data.get('correct')
    if correct is None or not 0 <= correct < len(raw) or not raw[correct]:
        raise BankError(_('Отметьте верный вариант.'))
    passage = data.get('passage')
    if passage is not None and (passage.language != language or passage.is_deleted):
        raise BankError(_('Текст для чтения должен быть на языке вопроса.'))
    return {
        'section': section.key, 'language': language,
        'topic': clean_text(data.get('topic'), TOPIC_MAX, _('Тема'), required=False),
        'text': clean_text(data.get('text'), TEXT_MAX, _('Вопрос')),
        'options': options, 'correct': sum(1 for value in raw[:correct] if value),
        'explanation': clean_text(data.get('explanation'), EXPLANATION_MAX, _('Пояснение'), required=False),
        'passage_id': passage.id if passage else None,
    }


def has_twin(fields, exclude_id=None):
    """The same question with the same options is already in the bank."""
    rows = OrtQuestion.objects.filter(language=fields['language'], section=fields['section'], text=fields['text'],
                                      passage_id=fields['passage_id'], is_deleted=False)
    if exclude_id:
        rows = rows.exclude(id=exclude_id)
    options = sorted(fields['options'])
    return any(sorted(other) == options for other in rows.values_list('options', flat=True))


def new_key(model, prefix):
    while True:
        key = '%s-%s' % (prefix, secrets.token_hex(6))
        if not model.objects.filter(key=key).exists():
            return key


def save_question(question, fields, profile, verified, active):
    """Creates or changes a question. "Checked" means checked in this wording: saving a new wording with the
    mark on records who saw it, saving without the mark removes it."""
    now = timezone.now()
    if question is None:
        question = OrtQuestion(key=new_key(OrtQuestion, 'u'), author=profile)
        changed = True
    else:
        changed = any(getattr(question, name) != fields[name] for name in CONTENT_FIELDS)
    for name, value in fields.items():
        setattr(question, name, value)
    question.is_active = active
    question.edited_at, question.edited_by = now, profile
    if not verified:
        question.verified_at = question.verified_by = None
    elif changed or question.verified_at is None:
        question.verified_at, question.verified_by = now, profile
    question.save()
    return question


def apply_action(action, ids, user):
    """A bulk action of the list page: (changed, left alone because the user may not)."""
    profile = user.profile
    rows = OrtQuestion.objects.filter(id__in=ids)
    rows = rows.filter(is_deleted=action == 'restore')
    skipped = 0
    if action in ('delete', 'restore') and not is_admin(user):
        skipped = rows.exclude(author=profile).count()
        rows = rows.filter(author=profile)
    now = timezone.now()
    values = {
        'verify': {'verified_at': now, 'verified_by': profile},
        'unverify': {'verified_at': None, 'verified_by': None},
        'hide': {'is_active': False}, 'show': {'is_active': True},
        'delete': {'is_deleted': True}, 'restore': {'is_deleted': False},
    }[action]
    return rows.update(edited_at=now, edited_by=profile, **values), skipped


def filtered(params, profile):
    """The questions of the list page for the chosen filters."""
    status = params.get('status', '')
    rows = OrtQuestion.objects.filter(is_deleted=status == 'deleted')
    if status == 'active':
        rows = rows.filter(is_active=True)
    elif status == 'hidden':
        rows = rows.filter(is_active=False)
    for name in ('section', 'language', 'topic'):
        if params.get(name):
            rows = rows.filter(**{name: params[name][:TOPIC_MAX]})
    if params.get('checked') == 'yes':
        rows = rows.filter(verified_at__isnull=False)
    elif params.get('checked') == 'no':
        rows = rows.filter(verified_at__isnull=True)
    if params.get('mine'):
        rows = rows.filter(author=profile)
    passage = params.get('passage', '')
    if passage.isdecimal() and len(passage) < 10:
        rows = rows.filter(passage_id=int(passage))
    query = params.get('q', '').replace('\x00', '').strip()[:100]
    if query:
        rows = rows.filter(Q(text__icontains=query) | Q(topic__icontains=query) | Q(key__iexact=query) |
                           Q(explanation__icontains=query))
    return rows.select_related('passage', 'verified_by__user', 'author__user').order_by('-id')


def save_passage(passage, data, profile):
    language = data.get('language')
    if passage is not None:
        # The questions of a text stay in its language.
        language = passage.language
    if language not in dict(ORT_LANGUAGES):
        raise BankError(_('Выберите язык.'))
    title = clean_text(data.get('title'), PASSAGE_TITLE_MAX, _('Заголовок'))
    text = clean_text(data.get('text'), PASSAGE_MAX, _('Текст'))
    if passage is None:
        passage = OrtPassage(key=new_key(OrtPassage, 'u'), author=profile, language=language)
    passage.title, passage.text = title, text
    passage.edited_at, passage.edited_by = timezone.now(), profile
    passage.save()
    return passage
