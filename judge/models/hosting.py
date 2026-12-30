"""«Проекты»: learners' web projects from their own GitHub repositories, built and run on the projects machine.

The site keeps everything that is decided here (who may have what, which commit runs, settings); the agent on the
VM (hosting/agent) only builds and runs what the site tells it (judge/utils/hosting/protocol.py).
"""
from django.db import models
from django.db.models import CASCADE, SET_NULL
from django.utils.translation import gettext_lazy as _
from fernet_fields import EncryptedTextField

from judge.models.profile import Profile


class HostingConfig(models.Model):
    """The settings of the platform, one row (pk=1, judge.utils.hosting.config.get_config())."""
    enabled = models.BooleanField(verbose_name=_('Раздел включён'), default=True)
    domain = models.CharField(verbose_name=_('Домен проектов'), max_length=120, default='oshsu.xyz')
    # After a change of the domain the old one keeps working until this time.
    old_domain = models.CharField(verbose_name=_('Прежний домен'), max_length=120, blank=True, default='')
    old_domain_until = models.DateTimeField(verbose_name=_('Прежний домен работает до'), null=True, blank=True)
    # Where the agent finds the site from inside the university network, the first one that answers is used.
    site_urls = models.CharField(verbose_name=_('Адреса сайта для агента'), max_length=500,
                                 default='https://olymp.oshsu.kg')
    vm_address = models.CharField(verbose_name=_('Адрес VM'), max_length=120, default='')
    cf_account_id = models.CharField(verbose_name=_('Cloudflare: аккаунт'), max_length=64, blank=True, default='')
    cf_tunnel_id = models.CharField(verbose_name=_('Cloudflare: туннель'), max_length=64, blank=True, default='')
    cf_tunnel_name = models.CharField(verbose_name=_('Cloudflare: имя туннеля'), max_length=64, default='projects')
    tunnel_service = models.CharField(verbose_name=_('Куда туннель ведёт запросы'), max_length=120,
                                      default='http://localhost:80')
    default_quota = models.PositiveSmallIntegerField(verbose_name=_('Проектов у пользователя'), default=1)
    teacher_quota = models.PositiveSmallIntegerField(verbose_name=_('Проектов у преподавателя'), default=1)
    memory_mb = models.PositiveIntegerField(verbose_name=_('Память проекта, МБ'), default=512)
    cpus = models.FloatField(verbose_name=_('Ядер на проект'), default=0.5)
    disk_mb = models.PositiveIntegerField(verbose_name=_('Диск проекта, МБ'), default=1024)
    app_memory_mb = models.PositiveIntegerField(verbose_name=_('Память базы для приложения, МБ'), default=96)
    build_minutes = models.PositiveSmallIntegerField(verbose_name=_('Время сборки, мин'), default=15)
    sleep_minutes = models.PositiveSmallIntegerField(verbose_name=_('Сон после простоя, мин'), default=20)
    max_awake = models.PositiveSmallIntegerField(verbose_name=_('Работающих одновременно'), default=20)
    rate_limit = models.PositiveIntegerField(verbose_name=_('Запросов в секунду на проект'), default=50)
    # Month and day the semesters end, "MM-DD"; a project lives until the next of them.
    fall_end = models.CharField(verbose_name=_('Конец осеннего семестра'), max_length=5, default='01-31')
    spring_end = models.CharField(verbose_name=_('Конец весеннего семестра'), max_length=5, default='06-30')
    # Days an archived project can still be brought back before it is removed for good.
    archive_days = models.PositiveSmallIntegerField(verbose_name=_('Дней в архиве'), default=60)
    updated = models.DateTimeField(verbose_name=_('Изменено'), auto_now=True)

    class Meta:
        verbose_name = _('Настройки проектов')
        verbose_name_plural = _('Настройки проектов')

    def __str__(self):
        return self.domain


class HostingAgent(models.Model):
    """The program on the VM. It asks to be connected; the owner of the platform allows it once on the site.

    The shared key of an allowed agent is in the secrets file (judge.utils.site_secrets, key `hosting_agent_key`),
    never in the database: `pending_key` holds it only until the agent is allowed."""
    PENDING = 'pending'
    ACTIVE = 'active'
    REVOKED = 'revoked'
    STATUS = ((PENDING, _('Ждёт подтверждения')), (ACTIVE, _('Подключён')), (REVOKED, _('Отключён')))

    agent_id = models.CharField(verbose_name=_('Код агента'), max_length=64, unique=True)
    status = models.CharField(verbose_name=_('Состояние'), max_length=8, choices=STATUS, default=PENDING)
    pending_key = models.CharField(max_length=128, blank=True, default='')
    # The first 16 hex digits of SHA-256 of the key: shown on the site, compared with the agent's log on the VM.
    fingerprint = models.CharField(verbose_name=_('Отпечаток'), max_length=16, blank=True, default='')
    version = models.CharField(verbose_name=_('Версия'), max_length=40, blank=True, default='')
    address = models.CharField(verbose_name=_('Адрес'), max_length=45, blank=True, default='')
    info = models.JSONField(verbose_name=_('Сведения'), default=dict, blank=True)
    created = models.DateTimeField(verbose_name=_('Обратился'), auto_now_add=True)
    approved = models.DateTimeField(verbose_name=_('Подключён'), null=True, blank=True)
    last_seen = models.DateTimeField(verbose_name=_('Последний сигнал'), null=True, blank=True)
    # Milliseconds of the last signed request: a request is taken only with a later time (no replays).
    last_time = models.BigIntegerField(default=0)
    # The newest figures of the VM (judge.utils.hosting.protocol, event "metrics"), for the dashboard.
    last_metrics = models.JSONField(default=dict, blank=True)

    class Meta:
        verbose_name = _('Агент проектов')
        verbose_name_plural = _('Агенты проектов')
        ordering = ['-created']

    def __str__(self):
        return self.agent_id


class GithubAccount(models.Model):
    """A user's GitHub account and the installation of the site's GitHub App on it. No user tokens are kept."""
    profile = models.OneToOneField(Profile, verbose_name=_('Пользователь'), related_name='github_account',
                                   on_delete=CASCADE)
    github_id = models.BigIntegerField(verbose_name=_('GitHub ID'), unique=True)
    login = models.CharField(verbose_name=_('Логин GitHub'), max_length=100)
    installation_id = models.BigIntegerField(verbose_name=_('Установка приложения'), null=True, blank=True)
    connected = models.DateTimeField(verbose_name=_('Подключён'), auto_now_add=True)

    class Meta:
        verbose_name = _('Аккаунт GitHub')
        verbose_name_plural = _('Аккаунты GitHub')

    def __str__(self):
        return self.login


class HostedProject(models.Model):
    WEB = 'web'
    APP = 'app'
    KINDS = ((WEB, _('Сайт')), (APP, _('База для приложения')))

    AUTO = 'auto'
    REACT = 'react'
    DJANGO = 'django'
    FLASK = 'flask'
    FASTAPI = 'fastapi'
    PHP = 'php'
    STATIC = 'static'
    NODE = 'node'
    DOCKER = 'docker'
    POCKETBASE = 'pocketbase'
    STACKS = ((AUTO, _('Определить само')), (REACT, 'React'), (DJANGO, 'Django'), (FLASK, 'Flask'),
              (FASTAPI, 'FastAPI'), (NODE, 'Node.js'), (PHP, 'PHP'), (STATIC, _('HTML, CSS, JS')),
              (DOCKER, 'Dockerfile'), (POCKETBASE, 'PocketBase'))
    BUILT_STACKS = (REACT, DJANGO, FLASK, FASTAPI, NODE, PHP, STATIC, DOCKER, POCKETBASE)

    NEW = 'new'
    QUEUED = 'queued'
    BUILDING = 'building'
    RUNNING = 'running'
    SLEEPING = 'sleeping'
    STOPPED = 'stopped'
    ERROR = 'error'
    BLOCKED = 'blocked'
    ARCHIVED = 'archived'
    DELETING = 'deleting'
    STATUS = ((NEW, _('Создан')), (QUEUED, _('В очереди')), (BUILDING, _('Собирается')), (RUNNING, _('Работает')),
              (SLEEPING, _('Спит')), (STOPPED, _('Остановлен')), (ERROR, _('Ошибка')),
              (BLOCKED, _('Заблокирован')), (ARCHIVED, _('В архиве')), (DELETING, _('Удаляется')))

    owner = models.ForeignKey(Profile, verbose_name=_('Владелец'), related_name='hosted_projects', on_delete=CASCADE)
    name = models.CharField(verbose_name=_('Название'), max_length=60)
    # The subdomain: <slug>.<domain>. Unique over the platform, judge.utils.hosting.rules.check_slug.
    slug = models.SlugField(verbose_name=_('Адрес'), max_length=40, unique=True)
    kind = models.CharField(verbose_name=_('Вид'), max_length=4, choices=KINDS, default=WEB)
    stack = models.CharField(verbose_name=_('Стек'), max_length=10, choices=STACKS, default=AUTO)
    # What the last build found when `stack` is auto.
    detected_stack = models.CharField(verbose_name=_('Определённый стек'), max_length=10, blank=True, default='')
    repo_full_name = models.CharField(verbose_name=_('Репозиторий'), max_length=200, blank=True, default='')
    repo_id = models.BigIntegerField(verbose_name=_('ID репозитория'), null=True, blank=True, db_index=True)
    branch = models.CharField(verbose_name=_('Ветка'), max_length=200, blank=True, default='')
    root_dir = models.CharField(verbose_name=_('Папка в репозитории'), max_length=200, blank=True, default='')
    status = models.CharField(verbose_name=_('Состояние'), max_length=8, choices=STATUS, default=NEW,
                              db_index=True)
    status_detail = models.CharField(verbose_name=_('Подробности'), max_length=300, blank=True, default='')
    always_on = models.BooleanField(verbose_name=_('Всегда работает'), default=False)
    # Not archived at the end of the semester (marked by a teacher or the administrator).
    keep = models.BooleanField(verbose_name=_('Не удалять в конце семестра'), default=False)
    kept_by = models.ForeignKey(Profile, verbose_name=_('Кто отметил'), related_name='+', null=True, blank=True,
                                on_delete=SET_NULL)
    expires = models.DateField(verbose_name=_('Работает до'), null=True, blank=True)
    archived_at = models.DateTimeField(verbose_name=_('В архиве с'), null=True, blank=True)
    blocked_reason = models.CharField(verbose_name=_('Причина блокировки'), max_length=300, blank=True, default='')
    # Personal limits of this project; empty means the owner's or the platform's.
    memory_mb = models.PositiveIntegerField(verbose_name=_('Память, МБ'), null=True, blank=True)
    cpus = models.FloatField(verbose_name=_('Ядер'), null=True, blank=True)
    disk_mb = models.PositiveIntegerField(verbose_name=_('Диск, МБ'), null=True, blank=True)
    # The build whose image runs now (a rollback points it to an older one).
    current_build = models.ForeignKey('HostedBuild', verbose_name=_('Работающая сборка'), related_name='+',
                                      null=True, blank=True, on_delete=SET_NULL)
    last_commit = models.CharField(verbose_name=_('Последний коммит'), max_length=40, blank=True, default='')
    last_commit_message = models.CharField(verbose_name=_('Сообщение коммита'), max_length=300, blank=True,
                                           default='')
    last_visit = models.DateTimeField(verbose_name=_('Последнее посещение'), null=True, blank=True)
    backup_at = models.DateTimeField(verbose_name=_('Резервная копия базы'), null=True, blank=True)
    backup_size = models.BigIntegerField(verbose_name=_('Размер копии, байт'), null=True, blank=True)
    created = models.DateTimeField(verbose_name=_('Создан'), auto_now_add=True)
    updated = models.DateTimeField(verbose_name=_('Изменён'), auto_now=True)

    class Meta:
        verbose_name = _('Проект')
        verbose_name_plural = _('Проекты')
        ordering = ['-created']

    def __str__(self):
        return self.slug

    @property
    def effective_stack(self):
        if self.kind == self.APP:
            return self.POCKETBASE
        return self.stack if self.stack != self.AUTO else (self.detected_stack or self.AUTO)


class HostedDomain(models.Model):
    """An extra domain of a project; only the administrator binds them."""
    project = models.ForeignKey(HostedProject, verbose_name=_('Проект'), related_name='domains', on_delete=CASCADE)
    domain = models.CharField(verbose_name=_('Домен'), max_length=200, unique=True)
    # What judge.utils.hosting.cloudflare did with the DNS record: ok, manual (zone not in the account), error text.
    dns_status = models.CharField(verbose_name=_('DNS'), max_length=200, blank=True, default='')
    added_by = models.ForeignKey(Profile, verbose_name=_('Кто добавил'), related_name='+', null=True, blank=True,
                                 on_delete=SET_NULL)
    created = models.DateTimeField(verbose_name=_('Добавлен'), auto_now_add=True)

    class Meta:
        verbose_name = _('Домен проекта')
        verbose_name_plural = _('Домены проектов')
        ordering = ['domain']

    def __str__(self):
        return self.domain


class ProjectEnv(models.Model):
    """An environment variable of a project; the value is encrypted and never shown again after saving."""
    project = models.ForeignKey(HostedProject, verbose_name=_('Проект'), related_name='env', on_delete=CASCADE)
    key = models.CharField(verbose_name=_('Имя'), max_length=100)
    value = EncryptedTextField(verbose_name=_('Значение'), blank=True, default='')
    updated = models.DateTimeField(verbose_name=_('Изменена'), auto_now=True)

    class Meta:
        verbose_name = _('Переменная окружения')
        verbose_name_plural = _('Переменные окружения')
        ordering = ['key']
        unique_together = (('project', 'key'),)

    def __str__(self):
        return self.key


class HostedBuild(models.Model):
    PUSH = 'push'
    MANUAL = 'manual'
    CREATE = 'create'
    SETTINGS = 'settings'
    TRIGGERS = ((PUSH, _('Новый коммит')), (MANUAL, _('Вручную')), (CREATE, _('Создание')),
                (SETTINGS, _('Изменены настройки')))

    QUEUED = 'queued'
    BUILDING = 'building'
    SUCCESS = 'success'
    FAILED = 'failed'
    CANCELLED = 'cancelled'
    STATUS = ((QUEUED, _('В очереди')), (BUILDING, _('Собирается')), (SUCCESS, _('Готово')),
              (FAILED, _('Ошибка')), (CANCELLED, _('Отменена')))
    DONE = (SUCCESS, FAILED, CANCELLED)
    LOG_LIMIT = 300 * 1024

    project = models.ForeignKey(HostedProject, verbose_name=_('Проект'), related_name='builds', on_delete=CASCADE)
    number = models.PositiveIntegerField(verbose_name=_('Номер'))
    trigger = models.CharField(verbose_name=_('Причина'), max_length=8, choices=TRIGGERS, default=MANUAL)
    status = models.CharField(verbose_name=_('Состояние'), max_length=9, choices=STATUS, default=QUEUED,
                              db_index=True)
    commit = models.CharField(verbose_name=_('Коммит'), max_length=40, blank=True, default='')
    commit_message = models.CharField(verbose_name=_('Сообщение коммита'), max_length=300, blank=True, default='')
    branch = models.CharField(verbose_name=_('Ветка'), max_length=200, blank=True, default='')
    stack = models.CharField(verbose_name=_('Стек'), max_length=10, blank=True, default='')
    log = models.TextField(verbose_name=_('Журнал сборки'), blank=True, default='')
    error = models.CharField(verbose_name=_('Ошибка'), max_length=300, blank=True, default='')
    # The image on the VM; a rollback runs it again while the agent still keeps it.
    image = models.CharField(verbose_name=_('Образ'), max_length=200, blank=True, default='')
    by = models.ForeignKey(Profile, verbose_name=_('Кто запустил'), related_name='+', null=True, blank=True,
                           on_delete=SET_NULL)
    created = models.DateTimeField(verbose_name=_('Создана'), auto_now_add=True, db_index=True)
    started = models.DateTimeField(verbose_name=_('Начата'), null=True, blank=True)
    finished = models.DateTimeField(verbose_name=_('Закончена'), null=True, blank=True)

    class Meta:
        verbose_name = _('Сборка проекта')
        verbose_name_plural = _('Сборки проектов')
        ordering = ['-id']
        unique_together = (('project', 'number'),)

    def __str__(self):
        return '%s #%d' % (self.project_id, self.number)


class AgentCommand(models.Model):
    """An order to the agent (judge.utils.hosting.protocol): handed out by the sync request, done when acknowledged."""
    project = models.ForeignKey(HostedProject, verbose_name=_('Проект'), related_name='commands', null=True,
                                blank=True, on_delete=CASCADE)
    kind = models.CharField(verbose_name=_('Команда'), max_length=16)
    payload = models.JSONField(default=dict, blank=True)
    created = models.DateTimeField(auto_now_add=True, db_index=True)
    sent = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    done = models.DateTimeField(null=True, blank=True, db_index=True)
    ok = models.BooleanField(null=True)
    error = models.CharField(max_length=300, blank=True, default='')

    class Meta:
        verbose_name = _('Команда агенту')
        verbose_name_plural = _('Команды агенту')
        ordering = ['id']

    def __str__(self):
        return '%s %s' % (self.kind, self.project_id)


class HostingQuota(models.Model):
    """A user's own limits in «Проекты», set in the admin; empty values mean the platform's."""
    profile = models.OneToOneField(Profile, verbose_name=_('Пользователь'), related_name='hosting_quota',
                                   on_delete=CASCADE)
    projects = models.PositiveSmallIntegerField(verbose_name=_('Проектов'), null=True, blank=True)
    memory_mb = models.PositiveIntegerField(verbose_name=_('Память, МБ'), null=True, blank=True)
    cpus = models.FloatField(verbose_name=_('Ядер'), null=True, blank=True)
    disk_mb = models.PositiveIntegerField(verbose_name=_('Диск, МБ'), null=True, blank=True)
    blocked = models.BooleanField(verbose_name=_('Заблокирован в «Проектах»'), default=False)
    blocked_reason = models.CharField(verbose_name=_('Причина'), max_length=300, blank=True, default='')
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _('Лимиты пользователя')
        verbose_name_plural = _('Лимиты пользователей')

    def __str__(self):
        return str(self.profile_id)


class HostingMetric(models.Model):
    """The VM each minute (event "metrics"); kept for 31 days."""
    time = models.DateTimeField(db_index=True)
    cpu = models.FloatField(default=0)               # percent of all cores
    mem_used = models.PositiveIntegerField(default=0)    # MB
    mem_total = models.PositiveIntegerField(default=0)
    disk_used = models.PositiveIntegerField(default=0)   # MB
    disk_total = models.PositiveIntegerField(default=0)
    awake = models.PositiveSmallIntegerField(default=0)
    sleeping = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['time']


class ProjectMetric(models.Model):
    """A project over ten minutes: visits, average CPU (percent of one core) and memory; kept for 31 days."""
    project = models.ForeignKey(HostedProject, related_name='metrics', on_delete=CASCADE)
    time = models.DateTimeField(db_index=True)
    visits = models.PositiveIntegerField(default=0)
    cpu = models.FloatField(default=0)
    mem = models.PositiveIntegerField(default=0)     # MB
    disk = models.PositiveIntegerField(default=0)    # MB

    class Meta:
        ordering = ['time']
        unique_together = (('project', 'time'),)


class HostedSubmission(models.Model):
    """A project handed in as the answer to a course step: the commit at that moment is what the teacher checks."""
    project = models.ForeignKey(HostedProject, verbose_name=_('Проект'), related_name='submissions',
                                on_delete=CASCADE)
    work = models.OneToOneField('CourseWork', verbose_name=_('Ответ'), related_name='hosted', on_delete=CASCADE)
    commit = models.CharField(verbose_name=_('Коммит'), max_length=40, blank=True, default='')
    build = models.ForeignKey(HostedBuild, verbose_name=_('Сборка'), related_name='+', null=True, blank=True,
                              on_delete=SET_NULL)
    url = models.CharField(verbose_name=_('Адрес'), max_length=255, blank=True, default='')
    created = models.DateTimeField(verbose_name=_('Сдан'), auto_now_add=True)

    class Meta:
        verbose_name = _('Сданный проект')
        verbose_name_plural = _('Сданные проекты')
        ordering = ['-created']
