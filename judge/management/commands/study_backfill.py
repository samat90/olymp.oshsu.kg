from django.core.management.base import BaseCommand
from django.db.models import Q

from judge.models import MiscConfig, Profile
from judge.utils import achievements

DONE_KEY = 'study_backfill_done'


class Command(BaseCommand):
    help = 'Gives users the achievements and experience for what they did earlier. Only adds, never deletes.'

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true', help='do nothing when it has already been run')

    def handle(self, *args, **options):
        if options['once'] and MiscConfig.objects.filter(key=DONE_KEY).exists():
            self.stdout.write('The achievements were counted earlier.')
            return
        active = Profile.objects.filter(
            Q(problem_count__gt=0) | Q(daily_activity__isnull=False) | Q(course_enrollments__isnull=False) |
            Q(contest_history__isnull=False) | Q(quiz_players__isnull=False) | Q(typing_results__isnull=False) |
            Q(card_states__isnull=False) | Q(ort_attempts__isnull=False),
        ).values_list('id', flat=True).distinct()
        users = granted = 0
        for profile in Profile.objects.filter(id__in=list(active)).iterator():
            # Old achievements appear without pop-ups.
            granted += len(achievements.evaluate(profile, notify=False))
            users += 1
        MiscConfig.objects.get_or_create(key=DONE_KEY, defaults={'value': '1'})
        self.stdout.write('Users counted: %d, achievements added: %d' % (users, granted))
