import os

from django.test import TestCase, override_settings

from judge.management.commands.load_courses import DEFAULT_DIR, read_folder, validate
from judge.models.tests.util import needs_files

HOURS = {'informatika8': {1: 16, 2: 16, 3: 20, 4: 16}, 'informatika9': {1: 8, 2: 8, 3: 10, 4: 8}}


@needs_files('scripts/content/courses/informatika8')
class SchoolContentTests(TestCase):
    def test_the_courses_have_the_hours_of_the_calendar_plan(self):
        for folder, hours in HOURS.items():
            meta, modules = read_folder(os.path.join(DEFAULT_DIR, folder))
            validate(meta, modules)
            self.assertEqual({m['period']: len(m['lessons']) for m in modules}, hours, folder)
            titles = [lesson['title'] for m in modules for lesson in m['lessons']]
            self.assertEqual(len(titles), len(set(titles)), folder)
            for module in modules:
                self.assertEqual(module['lessons'][-1]['blocks'][-1]['type'], 'test', module['title'])

    def test_the_courses_load_with_marks_and_the_textbook(self):
        import shutil
        import tempfile
        from django.core.management import call_command
        from judge.models import Course, CourseBlock
        from judge.models.tests.util import create_user
        create_user(username='samat1')
        media = tempfile.mkdtemp(dir=None if os.name != 'posix' else '/tmp')
        self.addCleanup(shutil.rmtree, media)
        with override_settings(MEDIA_ROOT=media):
            for folder in HOURS:
                call_command('load_courses', '--only', folder, verbosity=0, stdout=open(os.devnull, 'w'))
        for key in ('inf8', 'inf9'):
            course = Course.objects.get(key=key)
            self.assertEqual((course.kind, course.auto_mode, course.modules.count()), ('school', False, 4))
            self.assertEqual(course.instructor_name, 'Карабаев Самат')
            self.assertTrue(CourseBlock.objects.filter(lesson__course=course, type=CourseBlock.FILE).exists())
            self.assertTrue(os.path.isfile(os.path.join(media, 'textbooks',
                                                        'informatika-%s-tsybulya.pdf' % key[-1])))
