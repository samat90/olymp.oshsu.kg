from django.db import migrations
from django.utils import timezone

SLUG = 'olimpiady-kazhdyj-mesyac'
TITLE = 'Открытая олимпиада ОшГУ каждый месяц и тренировки'

SUMMARY = ('С декабря на сайте каждый месяц 14 числа проходит открытая олимпиада по программированию, '
           'а тренировочные олимпиады открыты всегда.')

CONTENT = """С декабря на платформе два новых формата: ежемесячная открытая олимпиада и тренировочные олимпиады, которые открыты всегда. Всё собрано на странице [«Олимпиады»](/olympiads/).

## Открытая олимпиада ОшГУ

Олимпиада проходит каждый месяц 14 числа с 18:00 до 21:00 по времени Оша. Участвовать может любой желающий: школьники, студенты, учителя. Первая олимпиада пройдёт 14 декабря 2026 года.

- 7 задач, от простых до сложных.
- Баллы начисляются за каждый пройденный тест, поэтому очки приносит и неполное решение.
- Вопросы жюри можно задать на вкладке «Вопросы».
- На странице олимпиады крупный таймер показывает, сколько времени осталось.
- После окончания результаты открыты всем, открываются разборы задач, задачи переходят в [архив](/problems/), а олимпиаду можно пройти виртуально.

Чтобы участвовать, заранее зарегистрируйтесь на сайте. В 18:00 откройте [олимпиаду](/contest/monthly202612) и нажмите «Участвовать».

## Тренировки

Тренировочные олимпиады открыты всегда. Уровней четыре: «Новичок», «Начинающий», «Средний» и «Продвинутый», по два варианта на каждый, в каждом варианте 5 задач из архива. Время у каждого участника своё и идёт с момента, когда он нажал «Участвовать»: от 2 до 3 часов в зависимости от уровня. В рейтинг тренировки не идут, так что можно спокойно готовиться.

## Что ещё нового

- Задачи в архиве размечены по 25 темам, и фильтр по темам теперь всегда под рукой.
- Преподаватели могут прикрепить к задаче условие в PDF, например скан бумажной олимпиады.
- В профиле можно указать свою школу, колледж или вуз: есть умный поиск по списку учебных заведений Кыргызстана, а если вашего нет, можно отправить заявку на добавление.
- Сайтом стало удобнее пользоваться с телефона.

Вопросы и предложения присылайте на [skarabaev@oshsu.kg](mailto:skarabaev@oshsu.kg).

---

**Кыргызча.** Декабрдан баштап сайтта ар айдын 14ү саат 18:00дөн 21:00гө чейин (Ош убактысы) ОшМУнун ачык олимпиадасы өтөт. Ага каалаган адам катыша алат: мектеп окуучулары, студенттер, мугалимдер. Биринчи олимпиада 2026-жылдын 14-декабрында болот: 7 маселе, упай ар бир өткөн тест үчүн берилет. Машыгуу олимпиадалары дайыма ачык: төрт деңгээл, ар биринде 5 маселе. Баары [«Олимпиадалар»](/olympiads/) барагында.

**English.** Starting in December, an open OshSU olympiad runs on the 14th of every month from 18:00 to 21:00 Osh time, and anyone can take part. The first one is on 14 December 2026: 7 problems, with points for every test passed. Training olympiads are always open, at four levels with 5 problems each. Everything is on the [Olympiads](/olympiads/) page.
"""


def forward(apps, schema_editor):
    alias = schema_editor.connection.alias
    BlogPost = apps.get_model('judge', 'BlogPost')
    Profile = apps.get_model('judge', 'Profile')
    # Added once; a post that already exists (even edited or hidden by an administrator) is left alone.
    if BlogPost.objects.using(alias).filter(slug=SLUG).exists():
        return
    post = BlogPost.objects.using(alias).create(slug=SLUG, title=TITLE, visible=True, sticky=False,
                                                publish_on=timezone.now(), content=CONTENT, summary=SUMMARY)
    author = Profile.objects.using(alias).filter(user__username='samat1').first()
    if author is not None:
        post.authors.add(author)


class Migration(migrations.Migration):
    dependencies = [
        ('judge', '0222_problem_statement_pdf'),
    ]
    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
