"""Preparation for the ORT: a bank of questions, practice, timed mock tests and the question of the day."""
from django.db import models
from django.db.models import CASCADE, SET_NULL
from django.utils.translation import gettext_lazy as _

from judge.models.profile import Profile

SECTIONS = (
    ('math', _('Математика')),
    ('analogy', _('Аналогии')),
    ('completion', _('Дополнение предложений')),
    ('reading', _('Чтение и понимание')),
    ('grammar', _('Практическая грамматика')),
)
SECTION_NAMES = dict(SECTIONS)
ORT_LANGUAGES = (('ru', 'Русский'), ('ky', 'Кыргызча'))


class OrtPassage(models.Model):
    """A text that several reading questions are about."""

    key = models.CharField(verbose_name=_('content key'), max_length=40, unique=True)
    language = models.CharField(verbose_name=_('language'), max_length=2, choices=ORT_LANGUAGES, default='ru')
    title = models.CharField(verbose_name=_('title'), max_length=200)
    text = models.TextField(verbose_name=_('text'))

    class Meta:
        verbose_name = _('reading text')
        verbose_name_plural = _('reading texts')
        ordering = ['language', 'key']

    def __str__(self):
        return self.title


class OrtQuestion(models.Model):
    key = models.CharField(verbose_name=_('content key'), max_length=40, unique=True)
    section = models.CharField(verbose_name=_('section'), max_length=10, choices=SECTIONS, db_index=True)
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

    class Meta:
        verbose_name = _('ORT question')
        verbose_name_plural = _('ORT questions')
        ordering = ['section', 'language', 'key']

    def __str__(self):
        return '%s: %s' % (self.key, self.text[:60])


class OrtAttempt(models.Model):
    MOCK = 'mock'
    TRAIN = 'train'
    KINDS = ((MOCK, _('Пробный тест')), (TRAIN, _('Тренировка')))

    profile = models.ForeignKey(Profile, verbose_name=_('user'), related_name='ort_attempts', on_delete=CASCADE)
    kind = models.CharField(verbose_name=_('type'), max_length=5, choices=KINDS)
    section = models.CharField(verbose_name=_('section'), max_length=10, choices=SECTIONS, blank=True)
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
