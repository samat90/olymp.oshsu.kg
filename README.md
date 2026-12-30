# OshSU Olymp

Платформа Ошского государственного университета для обучения программированию и олимпиад: [olymp.oshsu.kg](https://olymp.oshsu.kg).

## Возможности

- **Задачи с автоматической проверкой** на C, C++ 14/17/20, C#, F#, Go, Java, Kotlin, JavaScript (Node.js), Pascal, Python 3.14, Rust и Scratch 3.
- **Соревнования**: открытая олимпиада каждый месяц и тренировки, форматы IOI и ICPC, живое табло, вопросы жюри, итоги в Excel.
- **Задача дня**, уровни, достижения, прогресс, рейтинги школ и вузов.
- **Курсы** с уроками, заданиями и сертификатами; инструменты преподавателя: классы, журнал, посещаемость, проверка работ.
- **Викторины** для урока: ведущий показывает вопросы на экране, ученики отвечают с телефонов по PIN.
- **Компилятор** в браузере: проекты, файлы, терминал с вводом, ссылки на код.
- **Тренажёр слепой печати** на русском, кыргызском и английском.
- **Проекты**: студенты публикуют свои веб-приложения из своих репозиториев GitHub (React, Django, Flask, FastAPI, Node.js, PHP, статические сайты, Dockerfile) на поддоменах oshsu.xyz.
- **Олимп Класс**: программа для компьютерных классов на Windows ([klass/](klass/README.md)).
- Формы, сообщения, уведомления, игры, защита от списывания, три языка интерфейса, тёмная тема, вёрстка для телефонов.

## Устройство

| Папка | Что внутри |
|---|---|
| `dmoj/`, `judge/` | сайт на Django: модели, страницы, админка, тесты |
| `templates/`, `resources/` | шаблоны Jinja2, стили SCSS, скрипты и картинки |
| `runner/` | сервис запуска кода для компилятора |
| `websocket/` | сервер событий для живых страниц |
| `hosting/` | агент «Проектов»: сборка и запуск студенческих приложений в Docker |
| `klass/` | «Олимп Класс» на .NET |
| `scripts/`, `server-config/` | выкладка и обслуживание серверов, их настройки без секретов |

Стек: Django 5.2, Python 3.12, PostgreSQL, Redis, [DMOJ judge-server](https://github.com/DMOJ/judge-server), Node.js.

## Локальный запуск

Подробно: [scripts/dev/README.md](scripts/dev/README.md).

```bash
python3.12 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp dmoj/prod_settings.py.example dmoj/local_settings.py   # свои SECRET_KEY и база PostgreSQL
python manage.py migrate
python manage.py loaddata navbar language_small
python manage.py createsuperuser
sh make_style.sh && python manage.py collectstatic --noinput && python manage.py compilejsi18n
python manage.py runserver 127.0.0.1:8000
```

Тесты: `DJANGO_SETTINGS_MODULE=dmoj.ci_settings python manage.py test judge`.

## Выкладка

Каждый коммит в `main` проверяется в GitHub Actions. Серверы принимают только подписанные коммиты и обновляются сами после успешной проверки.

Пароли, ключи, адреса серверов, учётные записи и учебные материалы в репозитории не хранятся: они есть только на серверах.

## Безопасность

Если нашли уязвимость, напишите на почту ниже, не публикуя подробности в issues.

## Основа и лицензия

Сайт построен на открытом движке [DMOJ](https://github.com/DMOJ/site) (© авторы DMOJ). Весь код, включая изменения ОшГУ, распространяется под лицензией [AGPL-3.0](LICENSE).

## Контакты

Карабаев С. Э., кафедра информационных систем и программирования, ИМФТИТ, Ошский государственный университет: <skarabaev@oshsu.kg>.
