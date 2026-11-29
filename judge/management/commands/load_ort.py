"""Puts the ORT question bank of scripts/content/ort on the site.

Missing questions are added. Existing ones are rewritten only when the version of the bank has grown, and
never when somebody has changed them on the site or in the admin. Nothing is ever deleted.
Runs after every deploy (scripts/deploy.sh).
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from judge.models import MiscConfig, OrtPassage, OrtQuestion
from judge.utils import ort_content

VERSION_KEY = 'ort_bank_version'


class Command(BaseCommand):
    help = 'Add the ORT questions (and update them when the version of the bank has grown).'

    def add_arguments(self, parser):
        parser.add_argument('--dir', default=ort_content.DEFAULT_DIR)

    def handle(self, *args, **options):
        passages, questions = ort_content.load(options['dir'])
        stored = MiscConfig.objects.filter(key=VERSION_KEY).values_list('value', flat=True).first()
        update = stored is not None and int(stored or 0) < ort_content.VERSION
        added = changed = 0
        with transaction.atomic():
            texts = {}
            for spec in passages:
                fields = {k: spec[k] for k in ('language', 'title', 'text')}
                passage, created = OrtPassage.objects.get_or_create(key=spec['key'], defaults=fields)
                if update and not created:
                    OrtPassage.objects.filter(id=passage.id, edited_at__isnull=True).update(**fields)
                texts[spec['key']] = passage
            existing = set(OrtQuestion.objects.values_list('key', flat=True))
            for spec in questions:
                fields = {k: spec[k] for k in ('language', 'section', 'topic', 'text', 'options', 'correct',
                                               'explanation')}
                fields['passage'] = texts.get(spec['passage'])
                if spec['key'] not in existing:
                    OrtQuestion.objects.create(key=spec['key'], **fields)
                    added += 1
                elif update:
                    changed += OrtQuestion.objects.filter(key=spec['key'], edited_at__isnull=True).update(**fields)
            if stored is None or update:
                MiscConfig.objects.update_or_create(key=VERSION_KEY, defaults={'value': str(ort_content.VERSION)})
        self.stdout.write('ORT: added %d questions, updated %d, in the bank %d' %
                          (added, changed, OrtQuestion.objects.count()))
