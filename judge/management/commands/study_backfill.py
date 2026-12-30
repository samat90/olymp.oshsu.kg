from django.core.management.base import BaseCommand

from judge.models import ContestParticipation, CosmosExplored, CosmosProgress, CourseEnrollment, DailyActivity, \
    HanoiProgress, HostedProject, MiscConfig, Profile, PyLandProgress, PyLandProject, QuizPlayer, TypingResult, \
    UserAchievement
from judge.utils import achievements

# A new name each time the list of achievements grows, so that the next deploy counts everybody once more.
DONE_KEY = 'study_backfill_2026_12_30'


class Command(BaseCommand):
    help = 'Recounts the achievements and experience of everybody who did anything: gives what is due for earlier ' \
           'work and takes back what copied work no longer earns.'

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true', help='do nothing when it has already been run')
        parser.add_argument('--silent', action='store_true', help='no pop-ups for the achievements given now')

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
            PyLandProgress.objects.values_list('profile_id', flat=True),
            PyLandProject.objects.values_list('author_id', flat=True),
            CosmosProgress.objects.values_list('profile_id', flat=True),
            CosmosExplored.objects.values_list('profile_id', flat=True),
            HanoiProgress.objects.values_list('profile_id', flat=True),
            HostedProject.objects.values_list('owner_id', flat=True),
            UserAchievement.objects.values_list('profile_id', flat=True),
        )
        active = set()
        for ids in sources:
            active.update(ids.distinct().order_by())
        achievements.forget_courses()
        users = granted = taken = 0
        for profile in Profile.objects.filter(id__in=active).iterator():
            lost, new = achievements.recount(profile, notify=not options['silent'])
            taken += lost
            granted += len(new)
            users += 1
        MiscConfig.objects.get_or_create(key=DONE_KEY, defaults={'value': '1'})
        self.stdout.write('Users counted: %d, achievements added: %d, taken back: %d' % (users, granted, taken))
