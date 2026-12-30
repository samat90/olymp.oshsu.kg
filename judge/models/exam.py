"""Forms: tests, surveys and other work built on the quiz questions (section «Формы» of the site, «Тесты» before).

A test keeps its questions in a hidden quiz of its own (Quiz.purpose = exam), edited with the quiz editor, and may
draw more from the teacher's question bank (another hidden quiz, purpose = bank) by blocks of topic and difficulty.
Every student gets an attempt with a variant of their own: the questions, the order of the options and the
numbers of parametrised questions are fixed in the attempt when it starts, so editing the questions later does not
change work already started or handed in.

Nothing here punishes a student by itself: suspicious events are recorded for the teacher, who decides.
"""
import secrets

from django.db import models
from django.db.models import CASCADE, SET_NULL
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from judge.models.classroom import StudyGroup
from judge.models.profile import EncryptedNullCharField, Profile
from judge.models.quiz import Quiz

CODE_ALPHABET = 'ABCDEFGHJKLMNPRSTUVWXYZ'   # letters of the first codes (December 2026): they still open their tests
CODE_LENGTH = 6
KEY_ALPHABET = 'abcdefghijkmnpqrstuvwxyz23456789'


def is_exam_code(code):
    """Six digits (as a quiz PIN), or six letters of the first codes."""
    return len(code) == CODE_LENGTH and (code.isdigit() or all(ch in CODE_ALPHABET for ch in code))


def new_exam_code():
    """Six digits, as a quiz PIN, and never the PIN of a game being played: one field on the site takes both."""
    from judge.models.quiz import GameSession
    while True:
        code = '%06d' % secrets.SystemRandom().randint(100000, 999999)
        if Exam.objects.filter(code=code).exists():
            continue
        if GameSession.objects.filter(pin=code).exclude(status=GameSession.FINISHED).exists():
            continue
        return code


def new_exam_key():
    while True:
        key = ''.join(secrets.choice(KEY_ALPHABET) for _unused in range(10))
        if not Exam.objects.filter(key=key).exists():
            return key


class Exam(models.Model):
    SELF = 'self'
    LIVE = 'live'
    MODES = ((SELF, _('Самостоятельно')), (LIVE, _('Вживую на занятии')))

    author = models.ForeignKey(Profile, verbose_name=_('author'), related_name='exams', on_delete=CASCADE)
    title = models.CharField(verbose_name=_('title'), max_length=160)
    description = models.TextField(verbose_name=_('description'), blank=True, max_length=3000)
    key = models.CharField(verbose_name=_('key'), max_length=12, unique=True)
    code = models.CharField(verbose_name=_('room code'), max_length=CODE_LENGTH, unique=True)
    pool = models.OneToOneField(Quiz, verbose_name=_('questions'), related_name='exam', on_delete=CASCADE)
    group = models.ForeignKey(StudyGroup, verbose_name=_('study class'), null=True, blank=True,
                              related_name='exams', on_delete=SET_NULL)
    kind = models.CharField(verbose_name=_('kind'), max_length=12, default='control')
    mode = models.CharField(verbose_name=_('mode'), max_length=6, choices=MODES, default=SELF)
    settings = models.JSONField(verbose_name=_('settings'), default=dict, blank=True)
    # Answers are accepted while this is on and the time window (if any) is open.
    is_open = models.BooleanField(verbose_name=_('accepting answers'), default=False)
    opens_at = models.DateTimeField(verbose_name=_('opens'), null=True, blank=True)
    closes_at = models.DateTimeField(verbose_name=_('closes'), null=True, blank=True)
    # Live mode: {'status': lobby|question|finished, 'index': n, 'opened': unix time}
    live = models.JSONField(verbose_name=_('live state'), default=dict, blank=True)
    is_hidden = models.BooleanField(verbose_name=_('hidden by admin'), default=False)
    is_deleted = models.BooleanField(verbose_name=_('deleted by the author'), default=False)
    reminded = models.BooleanField(verbose_name=_('closing reminder sent'), default=False)
    done_notified = models.BooleanField(verbose_name=_('"all handed in" sent'), default=False)
    created = models.DateTimeField(verbose_name=_('created'), auto_now_add=True)
    updated = models.DateTimeField(verbose_name=_('updated'), auto_now=True, db_index=True)

    class Meta:
        verbose_name = _('form')
        verbose_name_plural = _('forms')
        ordering = ['-updated']

    def __str__(self):
        return self.title

    @staticmethod
    def is_admin(user):
        return user.is_authenticated and (user.is_superuser or (user.is_staff and user.has_perm('judge.change_exam')))

    @staticmethod
    def may_create(user):
        """Teachers with the right «Тесты» (given by an administrator) and site administrators."""
        if not user.is_authenticated:
            return False
        return Exam.is_admin(user) or user.profile.has_teacher_right('tests')

    @property
    def is_plain(self):
        """A form that only collects answers (a form or a poll), not a test."""
        return self.kind in ('form', 'survey')

    def can_edit(self, user):
        if not user.is_authenticated or self.is_deleted:
            return False
        if self.is_admin(user):
            return True
        return self.author_id == user.profile.id and user.profile.has_teacher_right('tests')

    def is_assistant(self, user):
        """An assistant checks open answers and sees the violations, but does not change the test."""
        if not user.is_authenticated or self.is_deleted:
            return False
        names = (self.settings or {}).get('assistants') or []
        return user.username.lower() in {str(n).lower() for n in names}

    def can_check(self, user):
        return self.can_edit(user) or self.is_assistant(user)

    def window_open(self, now=None):
        now = now or timezone.now()
        if self.opens_at and now < self.opens_at:
            return False
        if self.closes_at and now >= self.closes_at:
            return False
        return True

    def accepting(self, now=None):
        return self.is_open and not self.is_deleted and not self.is_hidden and self.window_open(now)

    @property
    def status(self):
        """open, scheduled (opens later), ended (the time is over) or closed (by the teacher)."""
        if not self.is_open or self.is_hidden:
            return 'closed'
        now = timezone.now()
        if self.opens_at and now < self.opens_at:
            return 'scheduled'
        if self.closes_at and now >= self.closes_at:
            return 'ended'
        return 'open'


class ExamBlock(models.Model):
    """A rule of the variant: `count` questions of this topic and difficulty, from the test or from the bank."""
    POOL = 'pool'
    BANK = 'bank'
    SOURCES = ((POOL, _('Вопросы формы')), (BANK, _('Мой банк')))

    exam = models.ForeignKey(Exam, verbose_name=_('form'), related_name='blocks', on_delete=CASCADE)
    order = models.PositiveSmallIntegerField(verbose_name=_('order'), default=0)
    source = models.CharField(verbose_name=_('source'), max_length=4, choices=SOURCES, default=POOL)
    topic = models.CharField(verbose_name=_('topic'), max_length=60, blank=True)
    difficulty = models.CharField(verbose_name=_('difficulty'), max_length=6, blank=True)
    count = models.PositiveSmallIntegerField(verbose_name=_('questions'), default=5)
    points = models.FloatField(verbose_name=_('points for a question'), null=True, blank=True)

    class Meta:
        verbose_name = _('form block')
        verbose_name_plural = _('form blocks')
        ordering = ['exam', 'order', 'id']


class ExamAttempt(models.Model):
    ACTIVE = 'active'
    SUBMITTED = 'submitted'
    CHECKING = 'checking'
    CHECKED = 'checked'
    ANNULLED = 'annulled'
    STATUSES = ((ACTIVE, _('В процессе')), (SUBMITTED, _('Сдана')), (CHECKING, _('На проверке')),
                (CHECKED, _('Проверена')), (ANNULLED, _('Аннулирована')))
    DONE = (SUBMITTED, CHECKING, CHECKED)

    exam = models.ForeignKey(Exam, verbose_name=_('form'), related_name='attempts', on_delete=CASCADE)
    profile = models.ForeignKey(Profile, verbose_name=_('user'), null=True, blank=True, related_name='exam_attempts',
                                on_delete=CASCADE)
    guest_name = models.CharField(verbose_name=_('guest name'), max_length=120, blank=True)
    guest_group = models.CharField(verbose_name=_('guest group'), max_length=60, blank=True)
    guest_token = models.CharField(verbose_name=_('guest token'), max_length=32, blank=True, db_index=True)
    number = models.PositiveSmallIntegerField(verbose_name=_('attempt number'), default=1)
    # The number of the fixed variant (ticket) when the test has them, 0 when every student has a variant of their own.
    variant_no = models.PositiveSmallIntegerField(verbose_name=_('variant number'), default=0)
    # [{'qid', 'key', 'payload', 'points', ...}] for every question of the variant, in the order shown.
    variant = models.JSONField(verbose_name=_('variant'), default=list, blank=True)
    status = models.CharField(verbose_name=_('status'), max_length=10, choices=STATUSES, default=ACTIVE,
                              db_index=True)
    started = models.DateTimeField(verbose_name=_('started'), default=timezone.now)
    deadline = models.DateTimeField(verbose_name=_('deadline'), null=True, blank=True)
    submitted = models.DateTimeField(verbose_name=_('handed in'), null=True, blank=True)
    position = models.PositiveSmallIntegerField(verbose_name=_('current question'), default=0)
    # {'<question number>': unix time it was first shown}, for the time limit of one question.
    timing = models.JSONField(verbose_name=_('question times'), default=dict, blank=True)
    # An adaptive test: {'total': questions in all, 'level': difficulty of the last question}.
    plan = models.JSONField(verbose_name=_('adaptive plan'), default=dict, blank=True)
    auto_score = models.FloatField(verbose_name=_('points by automatic checking'), default=0)
    score = models.FloatField(verbose_name=_('points'), default=0)
    max_score = models.FloatField(verbose_name=_('maximum points'), default=0)
    percent = models.FloatField(verbose_name=_('percent'), default=0)
    grade = models.CharField(verbose_name=_('grade'), max_length=8, blank=True)
    penalty = models.FloatField(verbose_name=_('points taken off'), default=0)
    events = models.PositiveIntegerField(verbose_name=_('recorded events'), default=0)
    device = models.CharField(verbose_name=_('device'), max_length=40, blank=True)
    ip = models.GenericIPAddressField(verbose_name=_('IP'), null=True, blank=True)
    may_retake = models.BooleanField(verbose_name=_('retake allowed'), default=False)

    class Meta:
        verbose_name = _('form response')
        verbose_name_plural = _('form responses')
        ordering = ['-started']
        indexes = [models.Index(fields=['exam', 'profile'])]

    def __str__(self):
        return '%s: %s #%d' % (self.exam, self.name, self.number)

    @property
    def name(self):
        if (self.exam.settings or {}).get('anonymous'):
            return _('Участник %(n)s') % {'n': self.id}
        if self.profile_id:
            from judge.utils.course_logic import student_name
            return student_name(self.profile.user)
        return self.guest_name or _('Гость')

    @property
    def is_done(self):
        return self.status in self.DONE


class ExamTemplate(models.Model):
    """Settings of a test saved by the teacher to start new tests with."""
    author = models.ForeignKey(Profile, verbose_name=_('author'), related_name='exam_templates', on_delete=CASCADE)
    title = models.CharField(verbose_name=_('title'), max_length=80)
    kind = models.CharField(verbose_name=_('kind'), max_length=12, default='control')
    mode = models.CharField(verbose_name=_('mode'), max_length=6, choices=Exam.MODES, default=Exam.SELF)
    settings = models.JSONField(verbose_name=_('settings'), default=dict, blank=True)
    created = models.DateTimeField(verbose_name=_('created'), auto_now_add=True)

    class Meta:
        verbose_name = _('form template')
        verbose_name_plural = _('form templates')
        ordering = ['title', 'id']

    def __str__(self):
        return self.title


class ExamAnswer(models.Model):
    attempt = models.ForeignKey(ExamAttempt, verbose_name=_('attempt'), related_name='answers', on_delete=CASCADE)
    index = models.PositiveSmallIntegerField(verbose_name=_('question number'))
    question_key = models.PositiveIntegerField(verbose_name=_('question id'), default=0, db_index=True)
    value = models.JSONField(verbose_name=_('answer'), null=True, blank=True)
    auto_points = models.FloatField(verbose_name=_('points by automatic checking'), null=True, blank=True)
    needs_review = models.BooleanField(verbose_name=_('needs the teacher'), default=False, db_index=True)
    ai_status = models.CharField(verbose_name=_('AI check'), max_length=8, blank=True, db_index=True)
    ai_points = models.FloatField(verbose_name=_('points by AI'), null=True, blank=True)
    ai_comment = models.CharField(verbose_name=_('AI comment'), max_length=500, blank=True)
    ai_confidence = models.FloatField(verbose_name=_('AI confidence'), null=True, blank=True)
    ai_criteria = models.JSONField(verbose_name=_('AI points by criteria'), default=list, blank=True)
    ai_probability = models.PositiveSmallIntegerField(verbose_name=_('looks AI-written, %'), null=True, blank=True)
    # judge/utils/ai_suspicion.py: 0 none, 1 slight, 2 strong, 3 almost certain (waits for the teacher).
    ai_level = models.PositiveSmallIntegerField(verbose_name=_('AI suspicion level'), default=0)
    # How the answer was entered on the page: pasted and typed characters, typing time, leaving the page.
    signals = models.JSONField(verbose_name=_('input signals'), default=dict, blank=True)
    final_points = models.FloatField(verbose_name=_('points'), null=True, blank=True)
    teacher_comment = models.CharField(verbose_name=_('teacher comment'), max_length=500, blank=True)
    graded_by = models.ForeignKey(Profile, verbose_name=_('checked by'), null=True, blank=True, related_name='+',
                                  on_delete=SET_NULL)
    graded_at = models.DateTimeField(verbose_name=_('checked'), null=True, blank=True)
    time_ms = models.PositiveIntegerField(verbose_name=_('time, ms'), default=0)
    is_fast = models.BooleanField(verbose_name=_('suspiciously fast'), default=False)
    answered = models.DateTimeField(verbose_name=_('answered'), auto_now=True)

    class Meta:
        verbose_name = _('form answer')
        verbose_name_plural = _('form answers')
        ordering = ['attempt', 'index']
        constraints = [models.UniqueConstraint(fields=['attempt', 'index'], name='exam_answer_unique')]

    @property
    def points(self):
        """Points that count: the teacher's, else the automatic ones."""
        if self.final_points is not None:
            return self.final_points
        return self.auto_points or 0


class ExamEvent(models.Model):
    HIDDEN = 'hidden'
    BLUR = 'blur'
    FULLSCREEN = 'fullscreen'
    COPY = 'copy'
    PASTE = 'paste'
    PRINTSCREEN = 'printscreen'
    CONTEXT = 'context'
    DEVICE = 'device'
    IP = 'ip'
    FAST = 'fast'
    KINDS = ((HIDDEN, _('Переход на другую вкладку')), (BLUR, _('Переключение на другое окно')),
             (FULLSCREEN, _('Выход из полноэкранного режима')), (COPY, _('Попытка копирования')),
             (PASTE, _('Попытка вставки')), (PRINTSCREEN, _('Снимок экрана (PrintScreen)')),
             (CONTEXT, _('Правый клик')), (DEVICE, _('Другое устройство')), (IP, _('Другой IP-адрес')),
             (FAST, _('Слишком быстрый ответ')))

    attempt = models.ForeignKey(ExamAttempt, verbose_name=_('attempt'), related_name='event_log', on_delete=CASCADE)
    kind = models.CharField(verbose_name=_('kind'), max_length=12, choices=KINDS)
    time = models.DateTimeField(verbose_name=_('time'), default=timezone.now, db_index=True)
    # Repeats within a few seconds are kept for the record but count as one.
    counted = models.BooleanField(verbose_name=_('counted'), default=True)
    detail = models.CharField(verbose_name=_('details'), max_length=200, blank=True)
    ip = models.GenericIPAddressField(verbose_name=_('IP'), null=True, blank=True)

    class Meta:
        verbose_name = _('form event')
        verbose_name_plural = _('form events')
        ordering = ['attempt', 'time', 'id']


class ExamDecision(models.Model):
    NONE = 'none'
    DEDUCT = 'deduct'
    ANNUL = 'annul'
    RETAKE = 'retake'
    RESTORE = 'restore'
    ACTIONS = ((NONE, _('Без мер')), (DEDUCT, _('Снять баллы')), (ANNUL, _('Аннулировать попытку')),
               (RETAKE, _('Разрешить пересдачу')), (RESTORE, _('Вернуть попытку')))

    attempt = models.ForeignKey(ExamAttempt, verbose_name=_('attempt'), related_name='decisions', on_delete=CASCADE)
    teacher = models.ForeignKey(Profile, verbose_name=_('teacher'), null=True, blank=True, related_name='+',
                                on_delete=SET_NULL)
    action = models.CharField(verbose_name=_('decision'), max_length=8, choices=ACTIONS)
    points = models.FloatField(verbose_name=_('points'), default=0)
    reason = models.CharField(verbose_name=_('reason'), max_length=500)
    time = models.DateTimeField(verbose_name=_('time'), auto_now_add=True)

    class Meta:
        verbose_name = _('teacher decision')
        verbose_name_plural = _('teacher decisions')
        ordering = ['-time']


class ExamAppeal(models.Model):
    OPEN = 'open'
    ACCEPTED = 'accepted'
    REJECTED = 'rejected'
    STATUSES = ((OPEN, _('Ждёт ответа')), (ACCEPTED, _('Принята')), (REJECTED, _('Отклонена')))

    answer = models.ForeignKey(ExamAnswer, verbose_name=_('answer'), related_name='appeals', on_delete=CASCADE)
    text = models.TextField(verbose_name=_('text'), max_length=2000)
    status = models.CharField(verbose_name=_('status'), max_length=8, choices=STATUSES, default=OPEN,
                              db_index=True)
    reply = models.TextField(verbose_name=_('reply'), max_length=2000, blank=True)
    created = models.DateTimeField(verbose_name=_('created'), auto_now_add=True)
    replied = models.DateTimeField(verbose_name=_('replied'), null=True, blank=True)

    class Meta:
        verbose_name = _('appeal')
        verbose_name_plural = _('appeals')
        ordering = ['-created']


class ExamSimilarity(models.Model):
    """Two open answers to the same question that are very much alike: a signal for the teacher, not a verdict."""
    exam = models.ForeignKey(Exam, verbose_name=_('form'), related_name='similar_pairs', on_delete=CASCADE)
    question_key = models.PositiveIntegerField(verbose_name=_('question id'))
    first = models.ForeignKey(ExamAnswer, verbose_name=_('answer'), related_name='+', on_delete=CASCADE)
    second = models.ForeignKey(ExamAnswer, verbose_name=_('similar answer'), related_name='+', on_delete=CASCADE)
    score = models.FloatField(verbose_name=_('similarity'))

    class Meta:
        verbose_name = _('similar answers')
        verbose_name_plural = _('similar answers')
        ordering = ['-score']


class AIKey(models.Model):
    """A key of a language model provider.

    A key without an owner, or of the site's owner, is a key of the site. A user's own key serves only their own
    requests, and with `shared` also checks of works and materials of the site when the site's keys are used up
    (judge/utils/ai_pool.py). A key that hit its limit gives way to the next one.
    """
    PROVIDERS = (('gemini', 'Google Gemini'), ('groq', 'Groq'), ('openai', 'OpenAI'), ('anthropic', 'Anthropic'),
                 ('deepseek', 'DeepSeek'), ('mistral', 'Mistral'), ('openrouter', 'OpenRouter'),
                 ('nvidia', 'NVIDIA'), ('custom', _('Свой адрес (OpenAI-совместимый)')))

    provider = models.CharField(verbose_name=_('provider'), max_length=10, choices=PROVIDERS)
    model = models.CharField(verbose_name=_('model'), max_length=120, blank=True,
                             help_text=_('Пусто: модель по умолчанию для провайдера.'))
    base_url = models.URLField(verbose_name=_('Адрес'), max_length=300, blank=True,
                               help_text=_('Только для своего адреса, например https://example.com/v1'))
    key = EncryptedNullCharField(verbose_name=_('key'), max_length=300, null=True)
    daily_limit = models.PositiveIntegerField(verbose_name=_('requests a day'), null=True, blank=True,
                                              help_text=_('Пусто: без лимита.'))
    used_today = models.PositiveIntegerField(verbose_name=_('used today'), default=0)
    day = models.DateField(verbose_name=_('day of the count'), null=True, blank=True)
    priority = models.PositiveSmallIntegerField(verbose_name=_('priority'), default=10,
                                                help_text=_('Меньше число: ключ пробуется раньше.'))
    is_active = models.BooleanField(verbose_name=_('active'), default=True)
    shared = models.BooleanField(verbose_name=_('Для проверки работ сайта'), default=False,
                                 help_text=_('Ключ можно использовать для проверки работ и материалов сайта.'))
    for_generation = models.BooleanField(verbose_name=_('Генерация'), default=True,
                                         help_text=_('Викторины, курсы и вопросы форм.'))
    for_checks = models.BooleanField(verbose_name=_('Проверка'), default=True,
                                     help_text=_('Работы курсов и ответы форм.'))
    owner = models.ForeignKey(Profile, verbose_name=_('Владелец'), null=True, blank=True, related_name='ai_keys',
                              on_delete=CASCADE, help_text=_('Пусто: общий ключ сайта.'))
    note = models.CharField(verbose_name=_('note'), max_length=120, blank=True)
    last_error = models.CharField(verbose_name=_('last error'), max_length=200, blank=True)
    blocked_until = models.DateTimeField(verbose_name=_('Отдыхает до'), null=True, blank=True)
    created = models.DateTimeField(verbose_name=_('Добавлен'), null=True, blank=True, auto_now_add=True)

    class Meta:
        verbose_name = _('AI key')
        verbose_name_plural = _('AI keys')
        ordering = ['priority', 'id']

    def __str__(self):
        return '%s %s' % (self.get_provider_display(), self.note or self.model or self.tail())

    def tail(self):
        """The last characters of the key: the key itself is never shown back."""
        return '…' + (self.key or '')[-4:] if self.key else ''


class AICheckUsage(models.Model):
    """Answers a teacher had checked by AI on one day."""
    profile = models.ForeignKey(Profile, verbose_name=_('teacher'), related_name='ai_check_usage', on_delete=CASCADE)
    day = models.DateField(verbose_name=_('day'))
    count = models.PositiveIntegerField(verbose_name=_('checks'), default=0)

    class Meta:
        verbose_name = _('AI checks of a day')
        verbose_name_plural = _('AI checks of a day')
        ordering = ['-day', 'profile_id']
        constraints = [models.UniqueConstraint(fields=['profile', 'day'], name='ai_check_usage_unique')]


class AICheckAllowance(models.Model):
    """A daily limit of AI checks set for one teacher instead of the site-wide one."""
    profile = models.OneToOneField(Profile, verbose_name=_('teacher'), related_name='ai_check_allowance',
                                   on_delete=CASCADE)
    daily_limit = models.PositiveIntegerField(verbose_name=_('checks a day'), null=True, blank=True,
                                              help_text=_('Пусто: без лимита.'))

    class Meta:
        verbose_name = _('AI limit of a teacher')
        verbose_name_plural = _('AI limits of teachers')
