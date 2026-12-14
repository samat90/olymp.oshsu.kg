"""Tables of the former ORT section. The section is gone from the site; the tables stay so that its data
(attempts, the question bank) is not lost before it is deleted on purpose."""
from django.db import models
from django.db.models import CASCADE, SET_NULL
from django.utils.translation import get_language, gettext, gettext_lazy as _

from judge.models.profile import Profile

# The sections the site starts with. The list in use is the OrtSection table, edited on the site.
SECTIONS = (
    ('math', _('Математика')),
    ('analogy', _('Аналогии')),
    ('completion', _('Дополнение предложений')),
    ('reading', _('Чтение и понимание')),
    ('grammar', _('Практическая грамматика')),
)
SECTION_NAMES = dict(SECTIONS)
BUILTIN_RU = {'math': 'Математика', 'analogy': 'Аналогии', 'completion': 'Дополнение предложений',
              'reading': 'Чтение и понимание', 'grammar': 'Практическая грамматика'}
ORT_LANGUAGES = (('ru', 'Русский'), ('ky', 'Кыргызча'))


class OrtSection(models.Model):
    key = models.CharField(verbose_name=_('content key'), max_length=10, unique=True)
    title_ru = models.CharField(verbose_name=_('title in Russian'), max_length=80)
    title_ky = models.CharField(verbose_name=_('title in Kyrgyz'), max_length=80, blank=True)
    title_en = models.CharField(verbose_name=_('title in English'), max_length=80, blank=True)
    order = models.PositiveSmallIntegerField(verbose_name=_('order'), default=0)
    mock_count = models.PositiveSmallIntegerField(verbose_name=_('questions in the mock test'), default=10)
    is_hidden = models.BooleanField(verbose_name=_('hidden'), default=False)
    is_deleted = models.BooleanField(verbose_name=_('deleted'), default=False)

    class Meta:
        verbose_name = _('ORT section')
        verbose_name_plural = _('ORT sections')
        ordering = ['order', 'id']

    @property
    def name(self):
        """The title in the language of the page; built-in sections keep their translations."""
        language = (get_language() or 'ru')[:2]
        own = {'ru': self.title_ru, 'ky': self.title_ky, 'en': self.title_en}.get(language)
        if language == 'ru':
            return self.title_ru
        if own:
            return own
        # The translation of a built-in title only fits while the title was not changed.
        if BUILTIN_RU.get(self.key) == self.title_ru:
            return gettext(self.title_ru)
        return self.title_ru

    def __str__(self):
        return self.name


class OrtPassage(models.Model):
    """A text that several reading questions are about."""

    key = models.CharField(verbose_name=_('content key'), max_length=40, unique=True)
    language = models.CharField(verbose_name=_('language'), max_length=2, choices=ORT_LANGUAGES, default='ru')
    title = models.CharField(verbose_name=_('title'), max_length=200)
    text = models.TextField(verbose_name=_('text'))
    author = models.ForeignKey(Profile, verbose_name=_('author'), null=True, blank=True, related_name='+',
                               on_delete=SET_NULL)
    # Set when somebody changes the row on the site or in the admin: load_ort never rewrites it after that.
    edited_at = models.DateTimeField(verbose_name=_('edited on the site'), null=True, blank=True)
    edited_by = models.ForeignKey(Profile, verbose_name=_('edited by'), null=True, blank=True, related_name='+',
                                  on_delete=SET_NULL)
    is_deleted = models.BooleanField(verbose_name=_('deleted'), default=False, db_index=True)

    class Meta:
        verbose_name = _('reading text')
        verbose_name_plural = _('reading texts')
        ordering = ['language', 'key']

    def __str__(self):
        return self.title


class OrtQuestion(models.Model):
    key = models.CharField(verbose_name=_('content key'), max_length=40, unique=True)
    section = models.CharField(verbose_name=_('section'), max_length=10, db_index=True)
    language = models.CharField(verbose_name=_('language'), max_length=2, choices=ORT_LANGUAGES, default='ru',
                                db_index=True)
    topic = models.CharField(verbose_name=_('topic'), max_length=60, blank=True)
    passage = models.ForeignKey(OrtPassage, verbose_name=_('reading text'), null=True, blank=True,
                                related_name='questions', on_delete=SET_NULL)
    text = models.TextField(verbose_name=_('question'))
    options = models.JSONField(verbose_name=_('answer options'), default=list)
    correct = models.PositiveSmallIntegerField(verbose_name=_('number of the right option, from 0'))
    explanation = models.TextField(verbose_name=_('explanation'), blank=True)
    is_active = models.BooleanField(verbose_name=_('in use'), default=True, db_index=True)
    author = models.ForeignKey(Profile, verbose_name=_('author'), null=True, blank=True, related_name='+',
                               on_delete=SET_NULL)
    # Set when somebody changes the row on the site or in the admin: load_ort never rewrites it after that.
    edited_at = models.DateTimeField(verbose_name=_('edited on the site'), null=True, blank=True)
    edited_by = models.ForeignKey(Profile, verbose_name=_('edited by'), null=True, blank=True, related_name='+',
                                  on_delete=SET_NULL)
    is_deleted = models.BooleanField(verbose_name=_('deleted'), default=False, db_index=True)
    verified_at = models.DateTimeField(verbose_name=_('checked by a teacher at'), null=True, blank=True)
    verified_by = models.ForeignKey(Profile, verbose_name=_('checked by'), null=True, blank=True, related_name='+',
                                    on_delete=SET_NULL)

    class Meta:
        verbose_name = _('ORT question')
        verbose_name_plural = _('ORT questions')
        ordering = ['section', 'language', 'key']

    def __str__(self):
        return '%s: %s' % (self.key, self.text[:60])


class OrtAttempt(models.Model):
    MOCK = 'mock'
    TRAIN = 'train'
    FIX = 'fix'
    WEAK = 'weak'
    KINDS = ((MOCK, _('Пробный тест')), (TRAIN, _('Тренировка')), (FIX, _('Работа над ошибками')),
             (WEAK, _('Слабые темы')))
    # Rounds that repeat questions the user has already seen do not count in statistics and homework.
    COUNTED = (MOCK, TRAIN)

    profile = models.ForeignKey(Profile, verbose_name=_('user'), related_name='ort_attempts', on_delete=CASCADE)
    kind = models.CharField(verbose_name=_('type'), max_length=5, choices=KINDS)
    section = models.CharField(verbose_name=_('section'), max_length=10, blank=True)
    topic = models.CharField(verbose_name=_('topic'), max_length=60, blank=True)
    language = models.CharField(verbose_name=_('language'), max_length=2, choices=ORT_LANGUAGES, default='ru')
    question_ids = models.JSONField(verbose_name=_('question order'), default=list)
    answers = models.JSONField(verbose_name=_('answers'), default=dict, blank=True)
    started = models.DateTimeField(verbose_name=_('started'), auto_now_add=True, db_index=True)
    deadline = models.DateTimeField(verbose_name=_('time runs out'), null=True, blank=True)
    finished = models.DateTimeField(verbose_name=_('completed'), null=True, blank=True)
    score = models.PositiveSmallIntegerField(verbose_name=_('score'), default=0)
    total = models.PositiveSmallIntegerField(verbose_name=_('total'), default=0)
    by_section = models.JSONField(verbose_name=_('result by section'), default=dict, blank=True)

    class Meta:
        verbose_name = _('ORT attempt')
        verbose_name_plural = _('ORT attempts')
        ordering = ['-started', '-id']

    @property
    def percent(self):
        return round(100 * self.score / self.total) if self.total else 0


class OrtDayAnswer(models.Model):
    """The one answer a user gives to the question of the day."""

    profile = models.ForeignKey(Profile, verbose_name=_('user'), related_name='ort_day_answers', on_delete=CASCADE)
    date = models.DateField(verbose_name=_('date'))
    question = models.ForeignKey(OrtQuestion, verbose_name=_('question'), related_name='+', on_delete=CASCADE)
    chosen = models.PositiveSmallIntegerField(verbose_name=_('chosen option'))
    is_correct = models.BooleanField(verbose_name=_('correct'))

    class Meta:
        verbose_name = _('answer to the question of the day')
        verbose_name_plural = _('answers to the question of the day')
        constraints = [models.UniqueConstraint(fields=['profile', 'date'], name='ort_day_answer_unique')]
