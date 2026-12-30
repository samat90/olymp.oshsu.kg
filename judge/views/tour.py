from django.http import HttpResponse
from django.views.decorators.http import require_POST

from judge.utils import tour


@require_POST
def done(request):
    """The tour was finished or skipped: not shown again until tour.VERSION goes up."""
    if request.user.is_authenticated and getattr(request, 'profile', None) is not None:
        tour.mark_done(request.profile)
    return HttpResponse(status=204)
