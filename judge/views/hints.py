"""Opening a hint on the problem page and the editor of hints for those who may edit the problem."""
from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from judge.jinja2.markdown import markdown
from judge.models import HintView, Problem, ProblemHint
from judge.utils import hints as logic

MAX_HINTS = 6
NEW_ROWS = 2


@require_POST
def open_hint(request, problem, hint_id):
    if not request.user.is_authenticated:
        return JsonResponse({'ok': False}, status=403)
    problem = get_object_or_404(Problem, code=problem)
    if not problem.is_accessible_by(request.user) or logic.hidden(request, problem):
        raise Http404()
    hint = get_object_or_404(ProblemHint, id=hint_id, problem=problem)
    if not problem.is_editable_by(request.user):
        if not logic.is_open(hint, logic.attempts(request.profile, problem)):
            return JsonResponse({'ok': False}, status=403)
        HintView.objects.get_or_create(profile=request.profile, hint=hint)
    engine = getattr(request.profile, 'math_engine', None)
    return JsonResponse({'ok': True, 'html': str(markdown(hint.text, 'problem', None if engine == 'auto' else engine))})


def whole_number(value, high, default):
    value = (value or '').strip()
    return min(int(value), high) if len(value) < 10 and value.isdecimal() else default


def read_row(post, prefix, hint):
    text = post.get(prefix + 'text', '').strip()[:20000]
    kind = post.get(prefix + 'kind')
    hint.kind = kind if kind in dict(ProblemHint.KINDS) else ProblemHint.HINT
    hint.order = whole_number(post.get(prefix + 'order'), 1000, hint.order or 0)
    default = logic.ANALYSIS_FAILS if hint.kind == ProblemHint.ANALYSIS else logic.FAILS_STEP * max(hint.order, 1)
    hint.after_fails = whole_number(post.get(prefix + 'fails'), 100, default)
    hint.after_minutes = whole_number(post.get(prefix + 'minutes'), 60 * 24 * 30, None)
    hint.text = text
    return hint


@login_required
def edit(request, problem):
    problem = get_object_or_404(Problem, code=problem)
    if not problem.is_editable_by(request.user):
        raise Http404()
    saved = False
    if request.method == 'POST':
        for hint in ProblemHint.objects.filter(problem=problem):
            prefix = 'h%d_' % hint.id
            if request.POST.get(prefix + 'delete'):
                hint.delete()
            elif request.POST.get(prefix + 'text', '').strip():
                read_row(request.POST, prefix, hint).save()
        for number in range(NEW_ROWS):
            prefix = 'new%d_' % number
            if request.POST.get(prefix + 'text', '').strip() and \
                    ProblemHint.objects.filter(problem=problem).count() < MAX_HINTS:
                read_row(request.POST, prefix, ProblemHint(problem=problem)).save()
        saved = True
    hints = sorted(ProblemHint.objects.filter(problem=problem),
                   key=lambda h: (h.kind == ProblemHint.ANALYSIS, h.order, h.id))
    last = max([h.order for h in hints if h.kind == ProblemHint.HINT] or [0])
    free = max(MAX_HINTS - len(hints), 0)
    new_rows = [{'prefix': 'new%d_' % n, 'order': last + n + 1, 'fails': logic.FAILS_STEP * (last + n + 1)}
                for n in range(min(NEW_ROWS, free))]
    return render(request, 'study/hints_edit.html', {
        'title': _('Подсказки: %s') % problem.name, 'problem': problem, 'hints': hints, 'new_rows': new_rows,
        'kinds': ProblemHint.KINDS, 'saved': saved,
    })
