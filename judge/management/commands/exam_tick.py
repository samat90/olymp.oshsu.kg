from django.core.management.base import BaseCommand

from judge.utils import exams


class Command(BaseCommand):
    help = 'Tests: hands in work whose time is over, sends the closing reminders, resumes AI checks left for a new day'

    def handle(self, *args, **options):
        exams.tick()
