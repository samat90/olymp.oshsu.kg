from django.db import migrations
from django.utils import timezone

OLD_MONTHLY = '''Открытая олимпиада ОшГУ по программированию. Проходит каждый месяц 14 числа \
с 18:00 до 21:00 по времени Оша. Участвовать может любой желающий: школьники, студенты, учителя.

- 7 задач: от простых до сложных.
- Баллы начисляются за каждый пройденный тест, поэтому очки можно набрать и неполным решением.
- Во время олимпиады вопросы жюри задаются на вкладке «Вопросы».
- После окончания результаты открыты всем, задачи переходят в общий архив, \
а олимпиаду можно пройти виртуально.
'''
NEW_MONTHLY = '''Открытая олимпиада ОшГУ по программированию: каждый месяц 14 числа, \
18:00–21:00 по времени Оша. Участвовать может любой.

- 7 задач, от простых до сложных.
- Баллы начисляются за каждый пройденный тест.
- Вопросы жюри — на вкладке «Вопросы».
- После окончания результаты открыты всем, олимпиаду можно пройти виртуально.
'''
OLD_TRAINING = '''Тренировочная олимпиада: открыта всегда. Время пошло с того момента, как вы нажали \
«Участвовать», и у каждого участника оно своё. В рейтинг не идёт. Задачи из общего архива.
'''
NEW_TRAINING = '''Тренировочная олимпиада: открыта всегда, время у каждого своё. В рейтинг не идёт.
'''
TAGS = {
    'monthly': ('Открытая олимпиада ОшГУ: каждый месяц 14 числа, участвует любой желающий.',
                'Открытая олимпиада ОшГУ: каждый месяц 14 числа.'),
    'training': ('Тренировочная олимпиада: открыта всегда, своё время с момента входа.',
                 'Тренировочная олимпиада: открыта всегда.'),
}


def shorten(apps, schema_editor):
    """Shorter descriptions of the olympiads that have not ended yet; past olympiads keep theirs."""
    Contest = apps.get_model('judge', 'Contest')
    ContestTag = apps.get_model('judge', 'ContestTag')
    for contest in Contest.objects.filter(end_time__gt=timezone.now()).only('id', 'description'):
        text = contest.description.replace('\r\n', '\n').strip()
        if text == OLD_MONTHLY.strip():
            Contest.objects.filter(id=contest.id).update(description=NEW_MONTHLY)
        elif text == OLD_TRAINING.strip():
            Contest.objects.filter(id=contest.id).update(description=NEW_TRAINING)
    for name, (old, new) in TAGS.items():
        ContestTag.objects.filter(name=name, description=old).update(description=new)


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0227_private_messages'),
    ]

    operations = [
        migrations.RunPython(shorten, migrations.RunPython.noop),
    ]
