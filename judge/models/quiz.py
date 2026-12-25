from django.db import models
from django.db.models import CASCADE, SET_NULL
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from judge.models.profile import Profile


class Quiz(models.Model):
    """A live classroom quiz: questions that players answer on their phones."""

    PUBLIC = 'public'
    LINK = 'link'
    ACCESS = ((PUBLIC, _('Открытая')), (LINK, _('По ссылке')))
    QUIZ = 'quiz'
    EXAM = 'exam'
    BANK = 'bank'
    PURPOSES = ((QUIZ, _('Викторина')), (EXAM, _('Вопросы теста')), (BANK, _('Банк вопросов')))
    THEMES = (('steppe', _('Степь')), ('lake', _('Иссык-Куль')), ('night', _('Ночь')), ('felt', _('Шырдак')))

    author = models.ForeignKey(Profile, verbose_name=_('author'), related_name='quizzes', on_delete=CASCADE)
    title = models.CharField(verbose_name=_('title'), max_length=120)
    description = models.TextField(verbose_name=_('description'), blank=True, max_length=2000)
    cover = models.ImageField(verbose_name=_('cover'), upload_to='quiz/', blank=True)
    theme = models.CharField(verbose_name=_('theme'), max_length=10, choices=THEMES, default='steppe')
    subject = models.CharField(verbose_name=_('subject'), max_length=60, blank=True, db_index=True)
    access = models.CharField(verbose_name=_('access'), max_length=8, choices=ACCESS, default=PUBLIC)
    key = models.CharField(verbose_name=_('link key'), max_length=12, unique=True)
    is_hidden = models.BooleanField(verbose_name=_('hidden by admin'), default=False)
    # A quiz is a game for everybody; the questions of a test and a teacher's bank are hidden quizzes that only
    # their author sees (judge.models.exam).
    purpose = models.CharField(verbose_name=_('purpose'), max_length=4, choices=PURPOSES, default=QUIZ,
                               db_index=True)
    # Deleted by the author: gone from the site, kept for the reports of games already played.
    is_deleted = models.BooleanField(verbose_name=_('deleted by the author'), default=False)
    copied_from = models.ForeignKey('self', verbose_name=_('copied from'), null=True, blank=True, on_delete=SET_NULL,
                                    related_name='copies')
    # Statistics of finished games, recounted from the games by judge.utils.quiz_stats.
    plays = models.PositiveIntegerField(verbose_name=_('games played'), default=0)
    hosted_plays = models.PositiveIntegerField(verbose_name=_('games with a host'), default=0)
    solo_plays = models.PositiveIntegerField(verbose_name=_('solo games'), default=0)
    participations = models.PositiveIntegerField(verbose_name=_('participations'), default=0)
    hosted_participations = models.PositiveIntegerField(verbose_name=_('participations in games with a host'),
                                                        default=0)
    unique_players = models.PositiveIntegerField(verbose_name=_('different players'), default=0)
    answers_counted = models.PositiveIntegerField(verbose_name=_('answers to questions with a right answer'),
                                                  default=0)
    answers_correct = models.PositiveIntegerField(verbose_name=_('correct answers'), default=0)
    last_played = models.DateTimeField(verbose_name=_('last played'), null=True, blank=True)
    created = models.DateTimeField(verbose_name=_('created'), auto_now_add=True)
    updated = models.DateTimeField(verbose_name=_('updated'), auto_now=True, db_index=True)

    class Meta:
        verbose_name = _('quiz')
        verbose_name_plural = _('quizzes')
        ordering = ['-updated']

    def __str__(self):
        return self.title

    @property
    def plays_label(self):
        """'Played N times' with the Russian ending that agrees with the number."""
        few = self.plays % 10 in (2, 3, 4) and self.plays % 100 not in (12, 13, 14)
        text = gettext('Сыграна {n} раза') if few else gettext('Сыграна {n} раз')
        return text.replace('{n}', str(self.plays))

    @property
    def average_group(self):
        """Players in one game with a host, or None without such games."""
        if not self.hosted_plays:
            return None
        return round(self.hosted_participations / self.hosted_plays, 1)

    @property
    def correct_percent(self):
        if not self.answers_counted:
            return None
        return int(100 * self.answers_correct / self.answers_counted + 0.5)

    @staticmethod
    def is_admin(user):
        """Site admins manage every quiz: superusers and staff allowed to change quizzes."""
        return user.is_authenticated and (user.is_superuser or (user.is_staff and user.has_perm('judge.change_quiz')))

    def can_edit(self, user):
        """The author or a site admin edits and deletes; other users only play and host."""
        if not user.is_authenticated or self.is_deleted:
            return False
        return self.author_id == user.profile.id or self.is_admin(user)

    def can_view(self, user):
        """Anyone may open, play and host a quiz unless an admin hid it."""
        if self.is_deleted:
            return False
        if self.purpose != self.QUIZ:
            # The questions of a test are no game for students: only their author (and admins) see them.
            return self.can_edit(user)
        if not self.is_hidden:
            return True
        return user.is_authenticated and (self.author_id == user.profile.id or self.is_admin(user))


class Question(models.Model):
    SINGLE = 'single'
    TRUEFALSE = 'truefalse'
    MULTI = 'multi'
    WORD = 'word'
    ORDER = 'order'
    CODE = 'code'
    TEXT = 'text'
    SLIDER = 'slider'
    PIN = 'pin'
    POLL = 'poll'
    CLOUD = 'cloud'
    OPEN = 'open'
    MATCH = 'match'
    FILL = 'fill'
    NUMBER = 'number'
    # Types of forms only (section «Формы»), in the manner of Google Forms.
    DROPDOWN = 'dropdown'
    SCALE = 'scale'
    GRID = 'grid'
    DATE = 'date'
    TIME = 'time'
    FILE = 'file'
    SECTION = 'section'
    TYPES = (
        (SINGLE, _('Один вариант')),
        (TRUEFALSE, _('Верно / Неверно')),
        (MULTI, _('Несколько верных')),
        (WORD, _('Собери слово')),
        (ORDER, _('Расставь по порядку')),
        (CODE, _('Что выведет код')),
        (TEXT, _('Введи ответ')),
        (SLIDER, _('Ползунок')),
        (PIN, _('Точка на картинке')),
        (POLL, _('Опрос')),
        (CLOUD, _('Облако слов')),
        (OPEN, _('Открытый ответ')),
        (MATCH, _('Сопоставление')),
        (FILL, _('Пропуски в тексте')),
        (NUMBER, _('Числовой ответ')),
        (DROPDOWN, _('Раскрывающийся список')),
        (SCALE, _('Шкала')),
        (GRID, _('Сетка')),
        (DATE, _('Дата')),
        (TIME, _('Время')),
        (FILE, _('Файл')),
        (SECTION, _('Раздел')),
    )
    UNSCORED = (POLL, CLOUD, OPEN)
    # Types only tests have: the live game does not show them.
    FORM_ONLY = (DROPDOWN, SCALE, GRID, DATE, TIME, FILE, SECTION)
    EXAM_ONLY = (MATCH, FILL, NUMBER) + FORM_ONLY
    # Types a test cannot grade (opinions, facts about the person, files); a section is a heading, not a question.
    EXAM_UNSCORED = (POLL, CLOUD, SCALE, GRID, DATE, TIME, FILE, SECTION)
    # Not answered at all.
    NO_ANSWER = (SECTION,)
    EASY, MEDIUM, HARD = 'easy', 'medium', 'hard'
    DIFFICULTIES = ((EASY, _('Лёгкий')), (MEDIUM, _('Средний')), (HARD, _('Сложный')))
    WEIGHTS = ((1, _('Обычный')), (2, _('Двойные очки')), (0, _('Без очков')))

    quiz = models.ForeignKey(Quiz, verbose_name=_('quiz'), related_name='questions', on_delete=CASCADE)
    order = models.PositiveSmallIntegerField(verbose_name=_('order'), default=0)
    type = models.CharField(verbose_name=_('type'), max_length=10, choices=TYPES, default=SINGLE)
    text = models.TextField(verbose_name=_('text'), max_length=2000, blank=True)
    code = models.TextField(verbose_name=_('code'), max_length=4000, blank=True)
    code_language = models.CharField(verbose_name=_('code language'), max_length=20, blank=True)
    image = models.ImageField(verbose_name=_('image'), upload_to='quiz/', blank=True)
    # A video from YouTube: only its id and start second; players load it from YouTube themselves.
    youtube_id = models.CharField(verbose_name=_('YouTube video'), max_length=11, blank=True)
    youtube_start = models.PositiveIntegerField(verbose_name=_('video start, s'), default=0)
    time_limit = models.PositiveSmallIntegerField(verbose_name=_('time, s'), default=20)
    weight = models.PositiveSmallIntegerField(verbose_name=_('points'), choices=WEIGHTS, default=1)
    explanation = models.TextField(verbose_name=_('explanation'), max_length=2000, blank=True)
    data = models.JSONField(verbose_name=_('parameters'), default=dict, blank=True)
    # For tests and the question bank.
    topic = models.CharField(verbose_name=_('topic'), max_length=60, blank=True, db_index=True)
    difficulty = models.CharField(verbose_name=_('difficulty'), max_length=6, choices=DIFFICULTIES, blank=True)
    points = models.FloatField(verbose_name=_('points in a test'), default=1)
    required = models.BooleanField(verbose_name=_('answer required'), default=False)
    # An open answer: {'reference': text, 'criteria': [{'text', 'points'}]}; AI checks only with criteria.
    rubric = models.JSONField(verbose_name=_('criteria'), default=dict, blank=True)

    class Meta:
        verbose_name = _('quiz question')
        verbose_name_plural = _('quiz questions')
        ordering = ['quiz', 'order', 'id']

    def __str__(self):
        return '%s #%d' % (self.quiz, self.order + 1)

    @property
    def scored(self):
        return self.type not in self.UNSCORED and self.weight > 0


class Option(models.Model):
    question = models.ForeignKey(Question, verbose_name=_('question'), related_name='options', on_delete=CASCADE)
    order = models.PositiveSmallIntegerField(verbose_name=_('order'), default=0)
    text = models.CharField(verbose_name=_('text'), max_length=300, blank=True)
    image = models.ImageField(verbose_name=_('image'), upload_to='quiz/', blank=True)
    is_correct = models.BooleanField(verbose_name=_('correct'), default=False)

    class Meta:
        verbose_name = _('quiz option')
        verbose_name_plural = _('quiz options')
        ordering = ['question', 'order', 'id']

    def __str__(self):
        return self.text


class GameSession(models.Model):
    # One hosted mode: the host runs the game from a computer or a phone, players see everything on their phones.
    HOST = HOST_SCREEN = 'screen'
    AUTO = 'auto'
    SOLO = 'solo'
    MODES = (
        (HOST, _('С ведущим')),
        (AUTO, _('Автоматически')),
        (SOLO, _('В одиночку')),
    )
    LOBBY = 'lobby'
    QUESTION = 'question'
    REVEAL = 'reveal'
    LEADERBOARD = 'leaderboard'
    FINISHED = 'finished'
    STATUSES = ((LOBBY, _('Лобби')), (QUESTION, _('Вопрос')), (REVEAL, _('Разбор')), (LEADERBOARD, _('Таблица')),
                (FINISHED, _('Завершена')))
    MAX_PLAYERS = 1000

    quiz = models.ForeignKey(Quiz, verbose_name=_('quiz'), related_name='games', on_delete=CASCADE)
    host = models.ForeignKey(Profile, verbose_name=_('host'), null=True, blank=True, related_name='hosted_games',
                             on_delete=SET_NULL)
    pin = models.CharField(verbose_name=_('PIN'), max_length=6, db_index=True)
    mode = models.CharField(verbose_name=_('mode'), max_length=6, choices=MODES, default=HOST_SCREEN)
    status = models.CharField(verbose_name=_('status'), max_length=12, choices=STATUSES, default=LOBBY)
    current = models.SmallIntegerField(verbose_name=_('current question'), default=-1)
    phase_started = models.DateTimeField(verbose_name=_('phase started'), null=True, blank=True)
    settings = models.JSONField(verbose_name=_('settings'), default=dict, blank=True)
    question_ids = models.JSONField(verbose_name=_('question order'), default=list, blank=True)
    snapshot = models.JSONField(verbose_name=_('questions at the start'), default=dict, blank=True)
    created = models.DateTimeField(verbose_name=_('created'), auto_now_add=True, db_index=True)
    finished = models.DateTimeField(verbose_name=_('finished'), null=True, blank=True)

    class Meta:
        verbose_name = _('quiz game')
        verbose_name_plural = _('quiz games')
        ordering = ['-created']

    def __str__(self):
        return '%s (%s)' % (self.quiz, self.pin)

    @property
    def is_active(self):
        return self.status != self.FINISHED


class Player(models.Model):
    game = models.ForeignKey(GameSession, verbose_name=_('game'), related_name='players', on_delete=CASCADE)
    profile = models.ForeignKey(Profile, verbose_name=_('user'), null=True, blank=True, related_name='quiz_players',
                                on_delete=SET_NULL)
    nickname = models.CharField(verbose_name=_('nickname'), max_length=24)
    avatar = models.PositiveSmallIntegerField(verbose_name=_('avatar'), default=0)
    token = models.CharField(verbose_name=_('guest token'), max_length=32, blank=True)
    score = models.IntegerField(verbose_name=_('score'), default=0)
    streak = models.PositiveSmallIntegerField(verbose_name=_('streak'), default=0)
    correct = models.PositiveSmallIntegerField(verbose_name=_('correct answers'), default=0)
    rank = models.PositiveIntegerField(verbose_name=_('place'), null=True, blank=True)
    is_removed = models.BooleanField(verbose_name=_('removed'), default=False)
    joined = models.DateTimeField(verbose_name=_('joined'), auto_now_add=True)

    class Meta:
        verbose_name = _('quiz player')
        verbose_name_plural = _('quiz players')
        ordering = ['game', '-score']
        indexes = [models.Index(fields=['game', '-score'])]

    def __str__(self):
        return self.nickname


class Answer(models.Model):
    player = models.ForeignKey(Player, verbose_name=_('player'), related_name='answers', on_delete=CASCADE)
    # Answers outlive a question deleted in the editor: old game reports keep them (see GameSession.snapshot).
    question = models.ForeignKey(Question, verbose_name=_('question'), related_name='answers', null=True,
                                 on_delete=SET_NULL)
    question_key = models.PositiveIntegerField(verbose_name=_('question id'), default=0, db_index=True)
    value = models.JSONField(verbose_name=_('answer'), null=True, blank=True)
    is_correct = models.BooleanField(verbose_name=_('correct'), default=False)
    fraction = models.FloatField(verbose_name=_('share correct'), default=0)
    points = models.IntegerField(verbose_name=_('points'), default=0)
    time_ms = models.PositiveIntegerField(verbose_name=_('time, ms'), default=0)
    created = models.DateTimeField(verbose_name=_('date'), auto_now_add=True)

    class Meta:
        verbose_name = _('quiz answer')
        verbose_name_plural = _('quiz answers')
        unique_together = ('player', 'question_key')


class QuizReport(models.Model):
    quiz = models.ForeignKey(Quiz, verbose_name=_('quiz'), related_name='reports', on_delete=CASCADE)
    author = models.ForeignKey(Profile, verbose_name=_('author'), null=True, blank=True, on_delete=SET_NULL)
    reason = models.TextField(verbose_name=_('reason'), max_length=1000)
    is_resolved = models.BooleanField(verbose_name=_('resolved'), default=False)
    created = models.DateTimeField(verbose_name=_('date'), auto_now_add=True)

    class Meta:
        verbose_name = _('quiz report')
        verbose_name_plural = _('quiz reports')
        ordering = ['is_resolved', '-created']
