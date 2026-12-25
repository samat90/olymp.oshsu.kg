import importlib
from datetime import timedelta

from django.apps import apps
from django.test import TestCase
from django.utils import timezone

from judge.models import ContestTag
from judge.models.tests.util import create_contest

migration = importlib.import_module('judge.migrations.0228_shorter_olympiad_texts')


class ShorterOlympiadTextsTest(TestCase):
    def test_open_olympiads_and_tags_get_the_short_texts(self):
        now = timezone.now()
        training = create_contest(key='tx_train', start_time=now - timedelta(days=1),
                                  end_time=now + timedelta(days=1000), description=migration.OLD_TRAINING)
        monthly = create_contest(key='tx_month', start_time=now + timedelta(days=30),
                                 end_time=now + timedelta(days=30, hours=3), description=migration.OLD_MONTHLY)
        past = create_contest(key='tx_past', start_time=now - timedelta(days=30),
                              end_time=now - timedelta(days=30) + timedelta(hours=3), description=migration.OLD_MONTHLY)
        own = create_contest(key='tx_own', start_time=now - timedelta(days=1),
                             end_time=now + timedelta(days=1), description='Своё описание.')
        ContestTag.objects.update_or_create(name='training', defaults={
            'color': '#1d8a5c', 'description': migration.TAGS['training'][0]})

        migration.shorten(apps, None)

        for contest in (training, monthly, past, own):
            contest.refresh_from_db()
        self.assertEqual(training.description, migration.NEW_TRAINING)
        self.assertEqual(monthly.description, migration.NEW_MONTHLY)
        self.assertEqual(past.description, migration.OLD_MONTHLY)
        self.assertEqual(own.description, 'Своё описание.')
        self.assertEqual(ContestTag.objects.get(name='training').description, migration.TAGS['training'][1])
