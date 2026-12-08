import os
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse

from judge.models import CourseMaterial, CourseModule
from judge.test_courses import CourseBase, add_lesson, make_course


@override_settings(LANGUAGE_CODE='ru')
class MaterialTests(CourseBase):
    def setUp(self):
        super().setUp()
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media)
        override = override_settings(MEDIA_ROOT=self.media)
        override.enable()
        self.addCleanup(override.disable)
        self.course = make_course(self.teacher)
        self.module = CourseModule.objects.create(course=self.course, title='Модуль')
        self.lesson = add_lesson(self.course, 'Урок 1', module=self.module)
        self.url = reverse('course_materials', args=[self.course.key])

    def add(self, user=None, **data):
        base = {'action': 'add', 'where': 'course', 'kind': 'file', 'title': 'Конспект'}
        base.update(data)
        if base['kind'] == 'file' and 'file' not in base:
            base['file'] = SimpleUploadedFile('конспект.pdf', b'%PDF-1.4 test')
        return self.login(user or self.teacher).post(self.url, base)

    def download(self, material, user):
        return self.login(user).get(reverse('course_material_file', args=[self.course.key, material.id]))

    def test_a_file_is_stored_in_the_course_folder(self):
        self.assertEqual(self.add().status_code, 302)
        material = CourseMaterial.objects.get()
        self.assertTrue(material.file.name.startswith('courses/%s/materials/' % self.course.key))
        self.assertEqual(material.file_name, 'конспект.pdf')
        self.assertTrue(os.path.isfile(os.path.join(self.media, material.file.name)))

    def test_only_the_team_adds_changes_and_removes(self):
        self.add()
        material = CourseMaterial.objects.get()
        for user in (self.student, self.other_teacher):
            self.assertEqual(self.login(user).get(self.url).status_code, 404)
            self.assertEqual(self.add(user).status_code, 404)
            self.assertEqual(self.login(user).post(self.url, {'action': 'delete', 'id': material.id}).status_code, 404)
        self.assertEqual(CourseMaterial.objects.count(), 1)
        self.login(self.teacher).post(self.url, {'action': 'delete', 'id': material.id})
        self.assertFalse(CourseMaterial.objects.exists())
        self.assertFalse(os.path.isfile(os.path.join(self.media, material.file.name)))

    def test_learners_download_and_strangers_do_not(self):
        self.add()
        material = CourseMaterial.objects.get()
        self.assertEqual(self.download(material, self.student).status_code, 404)
        self.enroll(self.course)
        response = self.download(material, self.student)
        self.assertEqual(response.status_code, 200)
        self.assertIn('attachment', response['Content-Disposition'])
        self.assertEqual(self.client.get(reverse('course_material_file', args=[self.course.key, material.id]))
                         .status_code, 302)

    def test_wrong_files_and_links_are_refused(self):
        self.add(file=SimpleUploadedFile('virus.exe', b'MZ'))
        self.add(file=SimpleUploadedFile('page.html', b'<script>'))
        self.add(kind='link', url='javascript:alert(1)')
        self.add(kind='video', url='')
        self.assertFalse(CourseMaterial.objects.exists())

    def test_links_videos_and_notes_show_where_they_belong(self):
        self.add(where='lesson:%d' % self.lesson.id, kind='video', title='Разбор',
                 url='https://youtu.be/dQw4w9WgXcQ')
        self.add(where='module:%d' % self.module.id, kind='link', title='Сайт', url='https://python.org')
        self.add(kind='note', title='Заметка', description='Принести тетрадь')
        self.enroll(self.course)
        client = self.login(self.student)
        lesson = client.get(reverse('course_lesson', args=[self.course.key, self.lesson.id]))
        self.assertContains(lesson, 'youtube-nocookie.com/embed/dQw4w9WgXcQ')
        self.assertContains(lesson, 'https://python.org')
        self.assertContains(client.get(reverse('course_detail', args=[self.course.key])), 'Принести тетрадь')

    def test_another_courses_lesson_is_not_a_target(self):
        other = add_lesson(make_course(self.other_teacher))
        self.assertEqual(self.add(where='lesson:%d' % other.id, kind='note').status_code, 404)

    def test_materials_are_moved_and_copied_with_the_course(self):
        self.add(kind='note', title='Первая')
        self.add(kind='note', title='Вторая')
        second = CourseMaterial.objects.get(title='Вторая')
        self.login(self.teacher).post(self.url, {'action': 'up', 'id': second.id})
        self.assertEqual([m.title for m in CourseMaterial.objects.order_by('order')], ['Вторая', 'Первая'])
        self.add()
        self.login(self.teacher).post(reverse('course_copy', args=[self.course.key]))
        names = list(CourseMaterial.objects.exclude(file='').values_list('file', flat=True))
        self.assertEqual(len(set(names)), 2)
