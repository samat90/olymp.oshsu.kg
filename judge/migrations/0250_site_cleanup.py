from django.db import migrations
from django.db.models import Count, Q

# Titles that the site gives a copy or a new quiz, in every interface language.
COPY_PREFIXES = ('Копия:', 'Көчүрмө:', 'Copy:')
NEW_TITLES = ('Новая викторина', 'Жаңы викторина', 'New quiz')


def forward(apps, schema_editor):
    alias = schema_editor.connection.alias

    # Copies and untouched new quizzes leave the catalog and the home page; the author still has them.
    Quiz = apps.get_model('judge', 'Quiz')
    copies = Q()
    for prefix in COPY_PREFIXES:
        copies |= Q(title__startswith=prefix)
    Quiz.objects.using(alias).filter(copies, purpose='quiz', access='public').update(access='link')
    empty = list(Quiz.objects.using(alias).filter(title__in=NEW_TITLES, purpose='quiz', access='public')
                 .annotate(n=Count('questions')).filter(n__lte=1).values_list('id', flat=True))
    Quiz.objects.using(alias).filter(id__in=empty).update(access='link')

    # One «Соревнования» page: the top menu leads where the home tile and the phone bar lead.
    NavigationBar = apps.get_model('judge', 'NavigationBar')
    NavigationBar.objects.using(alias).filter(path__in=('/contests/', '/contests')) \
        .update(path='/olympiads/', regex=r'^/(contest|olympiads)')

    # Empty places for the search engines' verification codes, filled in the admin (miscellaneous configuration).
    MiscConfig = apps.get_model('judge', 'MiscConfig')
    for key in ('google_site_verification', 'yandex_verification'):
        if not MiscConfig.objects.using(alias).filter(key=key).exists():
            MiscConfig.objects.using(alias).create(key=key, value='')

    # The April announcement is no longer pinned at the top of the news.
    BlogPost = apps.get_model('judge', 'BlogPost')
    BlogPost.objects.using(alias).filter(title__icontains='Неделя науки 2026', sticky=True).update(sticky=False)


class Migration(migrations.Migration):
    dependencies = [
        ('judge', '0249_problem_data_names'),
    ]

    operations = [
        migrations.RunPython(forward, migrations.RunPython.noop),
    ]
