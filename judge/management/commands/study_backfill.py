from django.core.management.base import BaseCommand

from judge.models import CardState, ContestParticipation, CourseEnrollment, DailyActivity, MiscConfig, \
    OrtAttempt, Profile, QuizPlayer, TypingResult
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
        # One small query per kind: joining them all at once multiplies the rows of an active user.
        sources = (
            Profile.objects.filter(problem_count__gt=0).values_list('id', flat=True),
            DailyActivity.objects.values_list('profile_id', flat=True),
            CourseEnrollment.objects.values_list('profile_id', flat=True),
            ContestParticipation.objects.values_list('user_id', flat=True),
            QuizPlayer.objects.exclude(profile=None).values_list('profile_id', flat=True),
            TypingResult.objects.values_list('user_id', flat=True),
            CardState.objects.values_list('profile_id', flat=True),
            OrtAttempt.objects.values_list('profile_id', flat=True),
        )
        active = set()
        for ids in sources:
            active.update(ids.distinct().order_by())
        users = granted = 0
        for profile in Profile.objects.filter(id__in=active).iterator():
            # Old achievements appear without pop-ups.
            granted += len(achievements.evaluate(profile, notify=False))
            users += 1
        MiscConfig.objects.get_or_create(key=DONE_KEY, defaults={'value': '1'})
        self.stdout.write('Users counted: %d, achievements added: %d' % (users, granted))
