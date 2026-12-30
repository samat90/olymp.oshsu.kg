from django.core.management.base import BaseCommand

from judge.utils import visit_stats, visit_stats_rescue


class Command(BaseCommand):
    help = ('Keeps the visit statistics in their own Redis database: moves them out of the database of the cache '
            '(--move) or merges them back from copies of the Redis file (--rdb). The database of the site is not used.')

    def add_arguments(self, parser):
        what = parser.add_mutually_exclusive_group(required=True)
        what.add_argument('--move', action='store_true', help='move the statistics out of the database of the cache')
        what.add_argument('--rdb', nargs='+', metavar='FILE', help='merge the statistics found in these RDB files')

    def handle(self, *args, **options):
        if visit_stats_rescue.cache_client() is None:
            self.stdout.write('The cache is not Redis: nothing to do.')
            return
        for name, info in sorted(visit_stats.get_client().info('keyspace').items()):
            self.stdout.write('%s: %s keys' % (name, info.get('keys')))
        if options['move']:
            count = visit_stats_rescue.move()
            self.stdout.write('Statistics keys moved out of the cache database: %s' % (count or 0))
        else:
            self.restore(options['rdb'])
        self.stdout.write('Statistics are counted since %s' % visit_stats.read()['since'])

    def restore(self, paths):
        failed = False
        for path in paths:
            try:
                self.stdout.write('%s: %d statistics keys' % (path, visit_stats_rescue.restore(path)))
            except Exception as error:      # one bad copy must not hide the others
                self.stderr.write('%s: not read: %s' % (path, error))
                failed = True
        for row in visit_stats.read()['days']:
            if row['users'] or row['guests']:
                self.stdout.write('  %(date)s: users %(users)d, guests %(guests)d, views %(views)d' % row)
        if failed:
            raise SystemExit(1)
