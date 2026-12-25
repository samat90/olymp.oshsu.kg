import shutil
import tempfile
from importlib import import_module

from django.apps import apps
from django.core.files.storage import default_storage
from django.test import override_settings

from judge.models import Course
from judge.models.tests.util import needs_files
from judge.test_courses import CourseBase

migration = import_module('judge.migrations.0266_oop_python_cover')


class OopPythonCoverTests(CourseBase):
    def setUp(self):
        super().setUp()
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, True)

    @needs_files('judge/migrations/oop_python_cover')
    def test_cover_added_once_and_teacher_cover_kept(self):
        with override_settings(MEDIA_ROOT=self.media):
            course = Course.objects.create(author=self.teacher.profile, key='oop-python', title='ООП',
                                           status=Course.PUBLISHED)
            migration.add_cover(apps, None)
            course.refresh_from_db()
            self.assertTrue(course.cover.name.startswith('courses/covers/'))
            self.assertTrue(default_storage.exists(course.cover.name))
            first = course.cover.name
            migration.add_cover(apps, None)
            course.refresh_from_db()
            self.assertEqual(course.cover.name, first)

    def test_no_course_no_error(self):
        with override_settings(MEDIA_ROOT=self.media):
            migration.add_cover(apps, None)
        self.assertFalse(Course.objects.filter(key='oop-python').exists())
