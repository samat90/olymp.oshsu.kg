"""Private messages: the list of dialogs, one dialog, sending, blocking and complaints."""
from django.contrib import messages as flash
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from judge.models import MESSAGE_MAX_LENGTH, Notification, PrivateMessage, Profile, UserBlock
from judge.utils import messages as logic, presence
from judge.utils.notifications import admins_with, notify

PAGE = 50


def error_text(code):
    return {
        'self': _('You cannot write to yourself.'),
        'inactive': _('This account is closed.'),
        'muted': _('Sending messages is closed for your account.'),
        'olympiad': _('Messages are closed while you take part in an olympiad.'),
        'blocked': _('This user does not take messages from you.'),
        'too_fast': _('Too many messages in a minute. Wait a little.'),
        'day_limit': _('The limit of messages for today is reached.'),
        'new_dialogs': _('Too many new dialogs today. Try tomorrow.'),
        'empty': _('The message is empty.'),
        'too_long': _('The message is too long: at most %(max)d characters.') % {'max': MESSAGE_MAX_LENGTH},
    }.get(code, _('The message was not sent.'))


def as_json(message, me):
    value = {'id': message.id, 'mine': message.sender_id == me.id, 'text': message.text,
             'time': message.created.isoformat(), 'read': message.read_at is not None}
    if value['mine']:
        value['status'] = logic.status(message)
    return value


def locked_page(request, contest):
    return render(request, 'messages/locked.html', {'title': _('Messages'), 'contest': contest}, status=403)


def other_profile(username):
    return get_object_or_404(Profile.objects.select_related('user'), user__username=username)


@login_required
def inbox(request):
    profile = request.profile
    contest = logic.running_olympiad(profile)
    if contest is not None:
        return locked_page(request, contest)
    rows = logic.dialogs(profile)
    people = Profile.objects.select_related('user').in_bulk([other for other, _m, _u in rows])
    dialogs = [(people[other], message, unread) for other, message, unread in rows if other in people]
    return render(request, 'messages/inbox.html', {'title': _('Messages'), 'dialogs': dialogs})


def _dialog(profile, other):
    return PrivateMessage.objects.filter(Q(sender=profile, recipient=other) | Q(sender=other, recipient=profile))


@login_required
def dialog(request, username):
    profile = request.profile
    contest = logic.running_olympiad(profile)
    if contest is not None:
        return locked_page(request, contest)
    other = other_profile(username)
    if other.id == profile.id:
        return HttpResponseRedirect(reverse('message_inbox'))
    if request.method == 'POST':
        try:
            logic.send(profile, other, request.POST.get('text', ''))
        except logic.MessageError as e:
            flash.error(request, error_text(e.code))
        return HttpResponseRedirect(reverse('message_dialog', args=[other.user.username]))

    rows = _dialog(profile, other)
    before = request.GET.get('before')
    if before and before.isdigit():
        rows = rows.filter(id__lt=int(before))
    page = list(rows.order_by('-id')[:PAGE + 1])
    has_older = len(page) > PAGE
    page = list(reversed(page[:PAGE]))
    logic.mark_read(profile, other)
    i_blocked = logic.has_blocked(profile, other)
    return render(request, 'messages/dialog.html', {
        'title': _('Dialog with %s') % other.user.username,
        'other': other,
        'chat': page,
        'has_older': has_older,
        'oldest': page[0].id if page else 0,
        'newest': page[-1].id if page else 0,
        'i_blocked': i_blocked,
        'presence': presence.of(other, hidden=i_blocked or logic.has_blocked(other, profile)),
        'max_length': MESSAGE_MAX_LENGTH,
    })


@login_required
@never_cache
def dialog_poll(request, username):
    profile = request.profile
    if logic.is_locked(profile):
        return JsonResponse({'locked': True, 'messages': []})
    other = other_profile(username)
    after = request.GET.get('after', '0')
    after = int(after) if after.isdigit() else 0
    rows = list(_dialog(profile, other).filter(id__gt=after).order_by('id')[:PAGE])
    if any(row.recipient_id == profile.id and row.read_at is None for row in rows):
        logic.mark_read(profile, other)
    delivered, read = logic.seen_upto(profile, other)
    hidden = UserBlock.objects.filter(Q(blocker=profile, blocked=other) | Q(blocker=other, blocked=profile)).exists()
    return JsonResponse({'locked': False, 'messages': [as_json(row, profile) for row in rows],
                         'delivered': delivered, 'read': read, 'presence': presence.of(other, hidden=hidden)})


@login_required
@require_POST
def dialog_send(request, username):
    """The same as posting the dialog form, for the page script: answers with the new message."""
    profile = request.profile
    other = other_profile(username)
    try:
        message = logic.send(profile, other, request.POST.get('text', ''))
    except logic.MessageError as e:
        return JsonResponse({'ok': False, 'error': error_text(e.code)}, status=400)
    return JsonResponse({'ok': True, 'message': as_json(message, profile)})


@login_required
@require_POST
def block(request, username):
    profile = request.profile
    other = other_profile(username)
    if other.id != profile.id:
        if request.POST.get('undo'):
            UserBlock.objects.filter(blocker=profile, blocked=other).delete()
            flash.success(request, _('%(user)s can write to you again.') % {'user': other.user.username})
        else:
            UserBlock.objects.get_or_create(blocker=profile, blocked=other)
            flash.success(request, _('%(user)s can no longer write to you.') % {'user': other.user.username})
        logic.forget_unread(profile.id)
    return HttpResponseRedirect(reverse('message_dialog', args=[other.user.username]))


@login_required
@require_POST
def report(request, pk):
    profile = request.profile
    message = get_object_or_404(PrivateMessage.objects.select_related('sender__user'), pk=pk, recipient=profile)
    if not message.reported:
        PrivateMessage.objects.filter(id=message.id).update(reported=True)
        notify(admins_with('judge.change_privatemessage'), Notification.MESSAGE_REPORT,
               data={'reporter': profile.user.username, 'user': message.sender.user.username},
               url=reverse('admin:judge_privatemessage_change', args=[message.id]))
    flash.success(request, _('Complaint sent.'))
    return HttpResponseRedirect(reverse('message_dialog', args=[message.sender.user.username]))
