import json

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from judge.models import MiscConfig
from judge.utils import course_restore

DONE_KEY = 'course_restore_old'
ERROR_KEY = 'course_restore_old_error'


class Command(BaseCommand):
    help = ('Gives old course work back the results it had before the recount of 18.12.2026, from the last daily '
            'backup made before it (judge/utils/course_restore.py). Certificates taken back stay taken back.')

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true', help='do nothing when it has already been run')
        parser.add_argument('--dump', help='the database dump to take the old results from')

    def handle(self, *args, **options):
        if options['once'] and MiscConfig.objects.filter(key=DONE_KEY).exists():
            self.stdout.write('Old course results were given back earlier.')
            return
        try:
            path = options.get('dump') or course_restore.find_dump()
        except course_restore.NoBackup as e:
            MiscConfig.objects.update_or_create(key=ERROR_KEY, defaults={'value': str(e)})
            self.stderr.write('Old course results were not given back: %s' % e)
            return
        with transaction.atomic():
            result = course_restore.restore(course_restore.dump_reader(path))
            result.update(at=timezone.now().isoformat(), dump=path)
            MiscConfig.objects.update_or_create(key=DONE_KEY,
                                                defaults={'value': json.dumps(result, ensure_ascii=False)})
            MiscConfig.objects.filter(key=ERROR_KEY).delete()
        total = result['total']
        counts = tuple(total.get(k, 0) for k in ('attempts', 'works', 'solutions', 'learners')) + (result['withheld'],)
        self.stdout.write('Old course results given back: attempts %d, works %d, solutions %d, learners %d; '
                          'certificates withheld %d' % counts)
