"""Olympiads are called contests on the site: the texts the site itself wrote into the database follow.

Names of the olympiads (Открытая олимпиада ОшГУ and so on) stay as they are. Past contests keep their texts.
"""
from django.db import migrations
from django.utils import timezone

OLD_TRAINING = 'Тренировочная олимпиада: открыта всегда, время у каждого своё. В рейтинг не идёт.'
NEW_TRAINING = 'Тренировка: открыта всегда, время у каждого своё. В рейтинг не идёт.\n'
OLD_SUMMARY = 'Тренировочная олимпиада, уровень «'
NEW_SUMMARY = 'Тренировка, уровень «'
OLD_VIRTUAL = 'олимпиаду можно пройти виртуально'
NEW_VIRTUAL = 'соревнование можно пройти виртуально'
TAGS = {'training': ('Тренировочная олимпиада: открыта всегда.', 'Тренировка: открыта всегда.')}
GROUPS = {'olympiad': ('Олимпиадные задачи', 'Задачи соревнований')}


def forward(apps, schema_editor):
    alias = schema_editor.connection.alias
    Contest = apps.get_model('judge', 'Contest')
    ContestTag = apps.get_model('judge', 'ContestTag')
    ProblemGroup = apps.get_model('judge', 'ProblemGroup')
    contests = Contest.objects.using(alias)
    for contest in contests.filter(end_time__gt=timezone.now()).only('id', 'description', 'summary'):
        description = contest.description.replace('\r\n', '\n')
        summary = contest.summary
        if description.strip() == OLD_TRAINING:
            description = NEW_TRAINING
        elif description.count(OLD_VIRTUAL) == 1 and description.startswith('Открытая олимпиада ОшГУ'):
            description = description.replace(OLD_VIRTUAL, NEW_VIRTUAL)
        if summary.startswith(OLD_SUMMARY):
            summary = NEW_SUMMARY + summary[len(OLD_SUMMARY):]
        if description != contest.description.replace('\r\n', '\n') or summary != contest.summary:
            contests.filter(id=contest.id).update(description=description, summary=summary)
    for name, (old, new) in TAGS.items():
        ContestTag.objects.using(alias).filter(name=name, description=old).update(description=new)
    for name, (old, new) in GROUPS.items():
        ProblemGroup.objects.using(alias).filter(name=name, full_name=old).update(full_name=new)


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0237_archive_editorial_drafts'),
    ]

    operations = [
        migrations.RunPython(forward, migrations.RunPython.noop),
    ]
