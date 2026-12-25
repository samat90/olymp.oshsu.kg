from django.core.management.base import BaseCommand

from judge.utils import computers


class Command(BaseCommand):
    help = '«Олимп Класс»: removes files sent to computers a week ago, stale commands and the old action log'

    def handle(self, *args, **options):
        done = computers.cleanup()
        self.stdout.write('files %(files)d, orphan files %(orphans)d, commands %(commands)d, '
                          'actions %(actions)d, program keys %(tokens)d' % done)
