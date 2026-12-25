"""Problems a teacher keeps in "My problems" on the site, without access to the admin pages."""
from django.db import models
from django.db.models import CASCADE
from django.utils.translation import gettext_lazy as _

from judge.models.problem import Problem
from judge.models.profile import Profile


class TeacherProblem(models.Model):
    """A problem created in "My problems". Only its owner sees and changes it there.

    Being listed as an author in the admin pages does not give this: a teacher must not be able to change or
    delete an archive or olympiad problem somebody once added them to.
    """
    problem = models.OneToOneField(Problem, verbose_name=_('problem'), related_name='teacher_record',
                                   on_delete=CASCADE)
    owner = models.ForeignKey(Profile, verbose_name=_('teacher'), related_name='teacher_problems',
                              on_delete=CASCADE)
    # "Deleted" by the teacher but kept, hidden, because other people's work depends on it.
    is_deleted = models.BooleanField(verbose_name=_('deleted by the author'), default=False)
    created = models.DateTimeField(verbose_name=_('created'), auto_now_add=True)
    updated = models.DateTimeField(verbose_name=_('updated'), auto_now=True)

    class Meta:
        verbose_name = _('teacher problem')
        verbose_name_plural = _('teacher problems')
        ordering = ['-created', '-id']

    def __str__(self):
        return '%s: %s' % (self.owner_id, self.problem_id)


class TeacherRequest(models.Model):
    """A user asks for the teacher status; an administrator approves it with chosen rights or rejects it."""
    PENDING, APPROVED, REJECTED = 'pending', 'approved', 'rejected'
    STATUSES = (
        (PENDING, _('На рассмотрении')),
        (APPROVED, _('Одобрена')),
        (REJECTED, _('Отклонена')),
    )

    user = models.ForeignKey(Profile, verbose_name=_('user'), related_name='teacher_requests', on_delete=CASCADE)
    last_name = models.CharField(verbose_name=_('Фамилия'), max_length=60)
    first_name = models.CharField(verbose_name=_('Имя'), max_length=60)
    middle_name = models.CharField(verbose_name=_('Отчество'), max_length=60, blank=True, default='')
    phone = models.CharField(verbose_name=_('Телефон'), max_length=32)
    workplace = models.CharField(verbose_name=_('Место работы'), max_length=160)
    position = models.CharField(verbose_name=_('Должность или предмет'), max_length=120)
    comment = models.TextField(verbose_name=_('Комментарий'), max_length=1000, blank=True, default='')
    status = models.CharField(verbose_name=_('Статус'), max_length=10, choices=STATUSES, default=PENDING,
                              db_index=True)
    rights = models.JSONField(verbose_name=_('Выданные права'), default=list, blank=True)
    reason = models.CharField(verbose_name=_('Причина отказа'), max_length=500, blank=True, default='')
    created = models.DateTimeField(verbose_name=_('Подана'), auto_now_add=True)
    decided = models.DateTimeField(verbose_name=_('Решение принято'), null=True, blank=True)
    decided_by = models.ForeignKey(Profile, verbose_name=_('Кто решил'), related_name='+', null=True, blank=True,
                                   on_delete=models.SET_NULL)

    class Meta:
        verbose_name = _('Заявка преподавателя')
        verbose_name_plural = _('Заявки преподавателей')
        ordering = ['-created', '-id']
        constraints = [
            models.UniqueConstraint(fields=['user'], condition=models.Q(status='pending'),
                                    name='one_pending_teacher_request'),
        ]

    def __str__(self):
        return '%s %s (%s)' % (self.last_name, self.first_name, self.get_status_display())

    @property
    def full_name(self):
        return ' '.join(part for part in (self.last_name, self.first_name, self.middle_name) if part)
