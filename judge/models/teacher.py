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
