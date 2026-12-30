"""The form a user fills in to ask for the teacher status."""
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _

from judge.utils import feedback, teacher_request as logic


@login_required
def ask(request):
    profile = request.profile
    if not logic.can_ask(profile):
        return redirect('user_page', request.user.username)
    values, missing = logic.initial_values(profile), []
    if request.method == 'POST':
        try:
            logic.submit(profile, request.POST)
        except logic.RequestError as error:
            missing = error.args[0]
            if 'state' in missing:
                return redirect('user_page', request.user.username)
            values = {name: request.POST.get(name, '') for name in logic.FIELDS}
        else:
            feedback.saved(request, _('Заявка отправлена'))
            return redirect('user_page', request.user.username)
    return render(request, 'teacher_request/form.html', {
        'title': _('Статус преподавателя'), 'values': values, 'missing': missing,
    })
