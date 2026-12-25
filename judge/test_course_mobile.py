"""The lesson on phones: the «Темы» sheet and the arrows; a learner's course card opens the lesson to go on with."""
from django.test import override_settings
from django.urls import reverse

from judge.models import CourseEnrollment
from judge.test_courses import CourseBase, add_block, add_lesson, make_course


@override_settings(LANGUAGE_CODE='ru')
class MobileLessonTests(CourseBase):
    def setUp(self):
        super().setUp()
        self.course = make_course(self.teacher, title='ООП на Python')
        self.lessons = [add_lesson(self.course, title) for title in ('Классы', 'Наследование', 'Полиморфизм')]
        for lesson in self.lessons:
            add_block(lesson, text='Текст')

    def lesson(self, client, n):
        return client.get(reverse('course_lesson', args=[self.course.key, self.lessons[n].id]))

    def test_the_topics_sheet_and_the_arrows(self):
        self.enroll(self.course)
        page = self.lesson(self.login(self.student), 1)
        self.assertContains(page, 'data-co-topics')
        self.assertContains(page, 'Темы · 2/3')
        self.assertContains(page, 'id="co-topics"')
        self.assertContains(page, 'data-co-topics-close')
        self.assertContains(page, reverse('course_lesson', args=[self.course.key, self.lessons[0].id]))
        self.assertContains(page, reverse('course_lesson', args=[self.course.key, self.lessons[2].id]))
        self.assertContains(page, 'Назад')
        self.assertContains(page, 'Далее')
        self.assertContains(page, reverse('course_detail', args=[self.course.key]))   # the way to the course page

    def test_a_learner_card_opens_the_lesson(self):
        enrollment = self.enroll(self.course)
        CourseEnrollment.objects.filter(id=enrollment.id).update(last_lesson=self.lessons[1])
        learn = reverse('course_learn', args=[self.course.key])
        client = self.login(self.student)
        self.assertContains(client.get(reverse('course_catalog')), 'href="%s"' % learn)
        self.assertContains(client.get(reverse('course_my')), 'href="%s"' % learn)
        self.assertRedirects(client.get(learn), reverse('course_lesson', args=[self.course.key, self.lessons[1].id]),
                             fetch_redirect_response=False)

    def test_others_open_the_course_page(self):
        learn = reverse('course_learn', args=[self.course.key])
        for client in (self.client, self.login(self.student), self.login(self.teacher)):
            self.assertNotContains(client.get(reverse('course_catalog')), 'href="%s"' % learn)
        self.enroll(self.course, self.teacher)
        self.assertNotContains(self.login(self.teacher).get(reverse('course_catalog')), 'href="%s"' % learn)

    def test_a_finished_course_card_opens_the_course_page(self):
        enrollment = self.enroll(self.course)
        CourseEnrollment.objects.filter(id=enrollment.id).update(completed_at='2026-12-01T10:00:00Z')
        client = self.login(self.student)
        learn = reverse('course_learn', args=[self.course.key])
        self.assertNotContains(client.get(reverse('course_catalog')), 'href="%s"' % learn)
        detail = reverse('course_detail', args=[self.course.key])
        self.assertContains(client.get(reverse('course_my')), 'href="%s"' % detail, count=2)
