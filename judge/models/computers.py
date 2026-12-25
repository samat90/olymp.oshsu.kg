"""«Олимп Класс»: pupils' computers that a teacher manages from the site (klass/PROTOCOL.md)."""
from django.db import models
from django.db.models import CASCADE, SET_NULL
from django.utils.translation import gettext_lazy as _

from judge.models.profile import Profile


class PcCode(models.Model):
    """The six digits a teacher types into the program on a pupil's computer to add it to their list."""
    owner = models.OneToOneField(Profile, verbose_name=_('Преподаватель'), related_name='pc_code', on_delete=CASCADE)
    code = models.CharField(verbose_name=_('Код'), max_length=6, unique=True)
    created = models.DateTimeField(verbose_name=_('Создан'), auto_now_add=True)

    class Meta:
        verbose_name = _('Код привязки')
        verbose_name_plural = _('Коды привязки')

    def __str__(self):
        return '%s: %s' % (self.owner_id, self.code)


class PcGroup(models.Model):
    """A group of computers of a teacher, a folder on the site: «Академия Купуева», «ОшГУ, ауд. 305»."""
    owner = models.ForeignKey(Profile, verbose_name=_('Преподаватель'), related_name='pc_groups', on_delete=CASCADE)
    name = models.CharField(verbose_name=_('Название'), max_length=60)
    created = models.DateTimeField(verbose_name=_('Создана'), auto_now_add=True)
    shared_with = models.ManyToManyField(Profile, verbose_name=_('Общий доступ'), related_name='shared_pc_groups',
                                         blank=True)

    class Meta:
        verbose_name = _('Группа компьютеров')
        verbose_name_plural = _('Группы компьютеров')
        ordering = ['name', 'id']

    def __str__(self):
        return self.name


class Computer(models.Model):
    owner = models.ForeignKey(Profile, verbose_name=_('Преподаватель'), related_name='computers', on_delete=CASCADE)
    group = models.ForeignKey(PcGroup, verbose_name=_('Группа'), related_name='computers', null=True, blank=True,
                              on_delete=SET_NULL)
    name = models.CharField(verbose_name=_('Имя'), max_length=64)
    # Chosen by the program at install; the same machine paired again keeps its record.
    machine = models.CharField(verbose_name=_('Код машины'), max_length=64, db_index=True)
    # SHA-256 of the bearer token; the token itself is never stored.
    token_hash = models.CharField(max_length=64, unique=True)
    locked = models.BooleanField(verbose_name=_('Заблокирован'), default=False)
    locked_by = models.ForeignKey(Profile, verbose_name=_('Кто заблокировал'), related_name='+', null=True, blank=True,
                                  on_delete=SET_NULL)
    os = models.CharField(verbose_name=_('Windows'), max_length=100, blank=True, default='')
    version = models.CharField(verbose_name=_('Версия программы'), max_length=20, blank=True, default='')
    user_name = models.CharField(verbose_name=_('Пользователь Windows'), max_length=100, blank=True, default='')
    lan_ip = models.CharField(verbose_name=_('Адрес в сети'), max_length=45, blank=True, default='')
    # For «Включить» (Wake-on-LAN): the network card's address and its network, "192.168.1.0/24".
    mac = models.CharField(verbose_name=_('MAC-адрес'), max_length=17, blank=True, default='')
    net = models.CharField(verbose_name=_('Сеть'), max_length=18, blank=True, default='', db_index=True)
    # The address the site sees: computers behind one router share it, so two schools' 192.168.1.0/24 differ.
    wan_ip = models.CharField(verbose_name=_('Внешний адрес'), max_length=45, blank=True, default='')
    screen = models.CharField(verbose_name=_('Экран'), max_length=20, blank=True, default='')
    created = models.DateTimeField(verbose_name=_('Привязан'), auto_now_add=True)
    last_seen = models.DateTimeField(verbose_name=_('Последний сигнал'), null=True, blank=True)

    class Meta:
        verbose_name = _('Компьютер')
        verbose_name_plural = _('Компьютеры')
        ordering = ['name', 'id']

    def __str__(self):
        return self.name


class PcCommand(models.Model):
    """A one-off order to a computer (message, clipboard, file); gone once the computer reports it done."""
    computer = models.ForeignKey(Computer, related_name='commands', on_delete=CASCADE)
    kind = models.CharField(max_length=20)
    payload = models.JSONField(default=dict)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']


class PcFile(models.Model):
    owner = models.ForeignKey(Profile, related_name='pc_files', on_delete=CASCADE)
    file = models.FileField(upload_to='pc-files/%Y%m/', max_length=200)
    name = models.CharField(max_length=200)
    size = models.PositiveIntegerField(default=0)
    computers = models.ManyToManyField(Computer, related_name='files', blank=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = _('Файл для компьютеров')
        verbose_name_plural = _('Файлы для компьютеров')


class PcAction(models.Model):
    """Who did what to which computer."""
    computer = models.ForeignKey(Computer, verbose_name=_('Компьютер'), related_name='actions', null=True,
                                 on_delete=SET_NULL)
    computer_name = models.CharField(verbose_name=_('Имя компьютера'), max_length=64, default='')
    owner = models.ForeignKey(Profile, verbose_name=_('Чей компьютер'), related_name='+', null=True,
                              on_delete=SET_NULL)
    actor = models.ForeignKey(Profile, verbose_name=_('Кто'), related_name='+', null=True, on_delete=SET_NULL)
    kind = models.CharField(verbose_name=_('Действие'), max_length=20, db_index=True)
    detail = models.CharField(verbose_name=_('Подробности'), max_length=200, blank=True, default='')
    ip = models.GenericIPAddressField(verbose_name=_('Адрес'), null=True, blank=True)
    created = models.DateTimeField(verbose_name=_('Когда'), auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = _('Действие с компьютером')
        verbose_name_plural = _('Журнал действий с компьютерами')
        ordering = ['-created', '-id']

    def __str__(self):
        return '%s %s' % (self.computer_name, self.kind)


class PcAppToken(models.Model):
    """The key of the teacher's program, given after «Разрешить» on the site; only its SHA-256 is kept."""
    profile = models.ForeignKey(Profile, verbose_name=_('Преподаватель'), related_name='pc_app_tokens',
                                on_delete=CASCADE)
    key = models.CharField(max_length=64, unique=True)
    name = models.CharField(verbose_name=_('Компьютер'), max_length=64, blank=True, default='')
    created = models.DateTimeField(verbose_name=_('Создан'), auto_now_add=True)
    last_used = models.DateTimeField(verbose_name=_('Последний вход'), null=True, blank=True)

    class Meta:
        verbose_name = _('Вход программы учителя')
        verbose_name_plural = _('Входы программы учителя')

    def __str__(self):
        return '%s: %s' % (self.profile_id, self.name)
