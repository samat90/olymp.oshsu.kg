import json

from django.core.management.base import BaseCommand
from django.utils import timezone

from judge.models import MiscConfig
from judge.utils import course_certificates_back

DONE_KEY = 'course_certificates_back'


class Command(BaseCommand):
    help = ('Gives back the course certificates taken back in the recount of 18.12.2026, with their own numbers '
            '(judge/utils/course_certificates_back.py).')

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true', help='do nothing when it has already been run')

    def handle(self, *args, **options):
        if options['once'] and MiscConfig.objects.filter(key=DONE_KEY).exists():
            self.stdout.write('Course certificates were given back earlier.')
            return
        if not MiscConfig.objects.filter(key='course_restore_old').exists():
            self.stdout.write('Old course results are not back yet; certificates wait for them.')
            return
        result = course_certificates_back.give_back()
        result['at'] = timezone.now().isoformat()
        MiscConfig.objects.update_or_create(key=DONE_KEY, defaults={'value': json.dumps(result, ensure_ascii=False)})
        self.stdout.write('Course certificates given back: %d; marks lifted without a certificate: %d'
                          % (result['returned'], result['unmarked']))
