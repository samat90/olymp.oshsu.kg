from django.core.management.base import BaseCommand

from judge.utils import site_cleanup


class Command(BaseCommand):
    help = 'Removes expired sign-ins, old read notifications, old AI day counters, empty quiz lobbies, left imports'

    def handle(self, *args, **options):
        done = site_cleanup.cleanup()
        self.stdout.write('sessions %(sessions)d, notifications %(notifications)d, AI day counters %(ai_days)d, '
                          'empty lobbies %(lobbies)d, left imports %(imports)d' % done)
