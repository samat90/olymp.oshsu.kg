"""A short hint for a failed build: the known cause read from the end of its log."""
import re

from django.utils.translation import gettext as _

TAIL = 20000

# (pattern, hint); the first that matches wins, so the narrow ones come first.
RULES = (
    (r"sqlalchemy\.dialects[:.]postgres\b", lambda m: _('DATABASE_URL в виде postgres://, нужен postgresql://')),
    (r"No module named '(psycopg2|psycopg)'",
     lambda m: _('Нет драйвера PostgreSQL: добавьте psycopg2-binary в requirements.txt')),
    (r"No module named '(MySQLdb|pymysql)'", lambda m: _('Нет драйвера MySQL: добавьте PyMySQL в requirements.txt')),
    (r"ModuleNotFoundError: No module named '([\w.]+)'",
     lambda m: _('Нет модуля %s: добавьте его в requirements.txt') % m.group(1).split('.')[0]),
    (r"Could not find a version that satisfies the requirement ([^\s(]+)",
     lambda m: _('Пакет %s не найден: проверьте requirements.txt') % m.group(1)),
    (r"Cannot find module '([^']+)'", lambda m: _('Нет модуля %s: добавьте его в package.json') % m.group(1)),
    (r'[Mm]issing script: "?start"?', lambda m: _('В package.json нет скрипта start')),
    (r'EADDRINUSE|[Aa]ddress already in use', lambda m: _('Порт занят: запускайте один сервер на порту из PORT')),
    (r'no answer on port (\d+)',
     lambda m: _('Нет ответа на порту %s: слушайте 0.0.0.0 и порт из PORT') % m.group(1)),
    (r'Could not resolve "([^"]+)" from "([^"]+)"|Module not found: Error: Can\'t resolve \'([^\']+)\' in \'([^\']+)\'',
     lambda m: _('Не найден файл %(file)s из %(where)s: проверьте имя, регистр букв на сервере важен') % {
         'file': m.group(1) or m.group(3), 'where': m.group(2) or m.group(4)}),
    (r'out of memory', lambda m: _('Не хватило памяти')),
    (r'executable file not found|exec format error|no command specified',
     lambda m: _('Не найдена команда запуска: проверьте CMD в Dockerfile')),
)


def hint(log, error=''):
    """'' when the cause is unknown."""
    text = '%s\n%s' % ((log or '')[-TAIL:], error or '')
    for pattern, make in RULES:
        found = re.search(pattern, text)
        if found:
            return make(found)
    return ''


# The agent's short reasons (hosting/agent/olymphost: docker.py, builder.py, detect.py, templates.py) as the learner
# reads them; anything else is shown as it came.
ERRORS = (
    (r'build failed', lambda m: _('Сборка не удалась')),
    (r'timeout', lambda m: _('Сборка не уложилась во время')),
    (r'disk', lambda m: _('На сервере мало места, попробуйте позже')),
    (r'cancelled', lambda m: _('Сборка отменена')),
    (r'newer build', lambda m: _('Заменена новой сборкой')),
    (r'stack not recognised.*', lambda m: _('Стек не определён: добавьте Dockerfile или выберите стек')),
    (r'start command not found.*', lambda m: _('Нет команды запуска: добавьте start в scripts в package.json')),
    (r'(\w+) application not found.*',
     lambda m: _('Не найдено приложение %(cls)s, например app = %(cls)s(__name__)') % {'cls': m.group(1)}),
    (r'Django settings not found.*', lambda m: _('В manage.py не найдены настройки Django')),
    (r'the newest PocketBase release could not be found.*',
     lambda m: _('Не удалось скачать PocketBase, попробуйте позже')),
    (r'Dockerfile not found', lambda m: _('Не найден Dockerfile')),
    (r'unknown stack (\S+)', lambda m: _('Неизвестный стек %s') % m.group(1)),
    (r'index\.html not found', lambda m: _('Не найден index.html')),
    (r'manage\.py not found', lambda m: _('Не найден manage.py')),
    (r'(?:the application did not start: )?no answer on port (\d+)',
     lambda m: _('Нет ответа на порту %s: слушайте 0.0.0.0 и порт из PORT') % m.group(1)),
)


def error_text(error):
    """The agent's reason in the learner's language when it is a known one."""
    error = (error or '').strip()
    for pattern, make in ERRORS:
        found = re.fullmatch(pattern, error)
        if found:
            return make(found)
    return error
