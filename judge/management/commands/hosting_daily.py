from django.core.management.base import BaseCommand

from judge.utils.hosting import lifetime


class Command(BaseCommand):
    help = '«Проекты»: warns a week before the end of the semester, archives expired projects, removes old ' \
           'archives and figures older than a month'

    def handle(self, *args, **options):
        done = lifetime.daily()
        if done['skipped']:
            self.stdout.write('skipped: an olympiad is running')
            return
        self.stdout.write('warned %(warned)d, archived %(archived)d, deleted %(deleted)d, figures %(figures)d' % done)
