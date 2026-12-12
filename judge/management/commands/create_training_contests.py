from django.core.management.base import BaseCommand
from django.utils import timezone

from judge.models import Contest, ContestProblem, ContestTag, Problem, Profile
from judge.utils import olympiads


class Command(BaseCommand):
    help = 'creates the training olympiads (always open) from the problem archive, by difficulty level'

    def handle(self, *args, **options):
        created = olympiads.ensure_training(Contest, ContestTag, ContestProblem, Problem, Profile, timezone.now())
        for contest in created:
            self.stdout.write('created %s: %s (%d problems)' % (contest.key, contest.name,
                                                                contest.contest_problems.count()))
        self.stdout.write('new olympiads: %d' % len(created))
