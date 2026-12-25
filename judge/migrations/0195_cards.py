from django.db import migrations, models
import django.db.models.deletion

from judge.migrations import _nav


def forward(apps, schema_editor):
    items = apps.get_model('judge', 'NavigationBar').objects.using(schema_editor.connection.alias)
    _nav.add_item(items, 'cards', 'Flashcards', '/cards/', '^/cards')


def backward(apps, schema_editor):
    items = apps.get_model('judge', 'NavigationBar').objects.using(schema_editor.connection.alias)
    _nav.remove_item(items, 'cards')


def pk():
    return ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID'))


def fk(to, related_name, verbose_name):
    return models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name=related_name, to=to,
                             verbose_name=verbose_name)


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0194_achievements'),
    ]

    operations = [
        migrations.CreateModel(
            name='Deck',
            fields=[
                pk(),
                ('title', models.CharField(max_length=120, verbose_name='title')),
                ('description', models.TextField(blank=True, max_length=2000, verbose_name='description')),
                ('subject', models.CharField(blank=True, db_index=True, max_length=60, verbose_name='subject')),
                ('language', models.CharField(choices=[('ru', 'Русский'), ('ky', 'Кыргызча'), ('en', 'English')],
                                              default='ru', max_length=2, verbose_name='language')),
                ('access', models.CharField(choices=[('public', 'Открытый'), ('link', 'По ссылке')],
                                            default='public', max_length=6, verbose_name='access')),
                ('key', models.CharField(max_length=24, unique=True, verbose_name='link key')),
                ('is_hidden', models.BooleanField(default=False, verbose_name='hidden by admin')),
                ('is_deleted', models.BooleanField(default=False, verbose_name='deleted by the author')),
                ('cards_count', models.PositiveIntegerField(default=0, verbose_name='cards')),
                ('created', models.DateTimeField(auto_now_add=True, verbose_name='created')),
                ('updated', models.DateTimeField(auto_now=True, db_index=True, verbose_name='updated')),
                ('author', fk('judge.profile', 'decks', 'author')),
            ],
            options={'verbose_name': 'card deck', 'verbose_name_plural': 'card decks', 'ordering': ['-updated']},
        ),
        migrations.CreateModel(
            name='Card',
            fields=[
                pk(),
                ('order', models.PositiveIntegerField(default=0, verbose_name='order')),
                ('front', models.TextField(max_length=1000, verbose_name='front side')),
                ('back', models.TextField(max_length=1000, verbose_name='back side')),
                ('deck', fk('judge.deck', 'cards', 'card deck')),
            ],
            options={'verbose_name': 'card', 'verbose_name_plural': 'cards', 'ordering': ['deck', 'order', 'id']},
        ),
        migrations.CreateModel(
            name='CardState',
            fields=[
                pk(),
                ('box', models.PositiveSmallIntegerField(default=0, verbose_name='box')),
                ('due', models.DateTimeField(db_index=True, verbose_name='next review')),
                ('reviews', models.PositiveIntegerField(default=0, verbose_name='reviews')),
                ('correct', models.PositiveIntegerField(default=0, verbose_name='correct answers')),
                ('card', fk('judge.card', 'states', 'card')),
                ('profile', fk('judge.profile', 'card_states', 'user')),
            ],
            options={'verbose_name': 'card progress', 'verbose_name_plural': 'card progress'},
        ),
        migrations.AddConstraint(
            model_name='cardstate',
            constraint=models.UniqueConstraint(fields=('profile', 'card'), name='card_state_unique'),
        ),
        migrations.CreateModel(
            name='DeckResult',
            fields=[
                pk(),
                ('score', models.PositiveSmallIntegerField(verbose_name='score')),
                ('total', models.PositiveSmallIntegerField(verbose_name='total')),
                ('details', models.JSONField(blank=True, default=list, verbose_name='answers')),
                ('created', models.DateTimeField(auto_now_add=True, db_index=True, verbose_name='created')),
                ('deck', fk('judge.deck', 'results', 'card deck')),
                ('profile', fk('judge.profile', 'deck_results', 'user')),
            ],
            options={'verbose_name': 'deck test result', 'verbose_name_plural': 'deck test results',
                     'ordering': ['-created', '-id']},
        ),
        migrations.RunPython(forward, backward),
    ]
