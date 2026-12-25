from django.core.management.base import BaseCommand
from django.utils import timezone

from judge.models import Contest, ContestTag, Profile
from judge.utils import olympiads


class Command(BaseCommand):
    help = 'creates hidden blanks of the next monthly olympiads (on the 14th, 18:00-21:00 in Osh)'

    def add_arguments(self, parser):
        parser.add_argument('--months', type=int, default=6, help='how many months ahead (default 6)')

    def handle(self, *args, **options):
        created = olympiads.ensure_monthly(Contest, ContestTag, Profile, timezone.now(), options['months'])
        for contest in created:
            self.stdout.write('created %s: %s' % (contest.key, contest.name))
        self.stdout.write('new olympiads: %d' % len(created))
