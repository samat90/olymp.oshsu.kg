"""Private messages: the list of dialogs, one dialog, sending, blocking, complaints and what a person can do with one
message (answer, forward, edit, delete for oneself or for everyone)."""
from datetime import timedelta, timezone as dt_timezone

from django.contrib import messages as flash
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import Http404, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.dates import MONTHS_ALT
from django.utils.translation import get_language, gettext as _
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
        'not_yours': _('This is not your message.'),
        'too_late': _('This message can no longer be edited.'),
        'gone': _('This message was deleted.'),
    }.get(code, _('The message was not sent.'))


def snippet(text, size=120):
    text = ' '.join(text.split())
    return text if len(text) <= size else text[:size - 1].rstrip() + '…'


def as_json(message, me, now=None):
    """What the page script draws for one message; never the text of a message deleted for everyone."""
    if (message.sender_id == me.id and message.hidden_by_sender) or \
            (message.recipient_id == me.id and message.hidden_by_recipient):
        return {'id': message.id, 'gone': True}
    deleted = message.deleted_at is not None
    value = {'id': message.id, 'mine': message.sender_id == me.id, 'text': '' if deleted else message.text,
             'time': message.created.isoformat(), 'read': message.read_at is not None, 'deleted': deleted,
             'edited': message.edited_at is not None and not deleted, 'forwarded': message.forwarded and not deleted}
    if value['mine']:
        value['status'] = logic.status(message)
        if logic.can_edit(message, now):
            value['edit_until'] = (message.created + logic.EDIT_WINDOW).isoformat()
    else:
        value['reported'] = message.reported
    reply = message.reply_to if message.reply_to_id and not deleted else None
    if reply is not None:
        value['reply'] = {'id': reply.id, 'mine': reply.sender_id == me.id, 'deleted': reply.deleted_at is not None,
                          'text': '' if reply.deleted_at else snippet(reply.text)}
    return value


def error_json(code, status=400):
    return JsonResponse({'ok': False, 'error': error_text(code)}, status=status)


def wants_json(request):
    return 'application/json' in request.headers.get('Accept', '')


def locked_page(request, contest):
    return render(request, 'messages/locked.html', {'title': _('Messages'), 'contest': contest}, status=403)


def other_profile(username):
    return get_object_or_404(Profile.objects.select_related('user'), user__username=username)


def month_names():
    """Month names as they stand after a day: «1 января», «1-январь»."""
    names = [str(MONTHS_ALT[i]) for i in range(1, 13)]
    return [name.lower() for name in names] if get_language() == 'ky' else names


def dialog_list(profile):
    rows = logic.dialogs(profile)
    people = Profile.objects.select_related('user').in_bulk([other for other, _m, _u in rows])
    return [(people[other], message, unread) for other, message, unread in rows if other in people]


@login_required
@never_cache
def inbox(request):
    profile = request.profile
    contest = logic.running_olympiad(profile)
    if contest is not None:
        if request.GET.get('part') == 'list':
            return JsonResponse({'locked': True}, status=403)
        return locked_page(request, contest)
    context = {'title': _('Messages'), 'dialogs': dialog_list(profile), 'current': None, 'pm_months': month_names()}
    if request.GET.get('part') == 'list':
        # The list alone, for the page script to put in place of the old one.
        return render(request, 'messages/list.html', context)
    return render(request, 'messages/inbox.html', context)


def _rows(profile, other):
    return logic.visible(profile, other).select_related('reply_to')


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
            logic.send(profile, other, request.POST.get('text', ''), reply_to=_reply_id(request))
        except logic.MessageError as e:
            flash.error(request, error_text(e.code))
        return HttpResponseRedirect(reverse('message_dialog', args=[other.user.username]))

    now = timezone.now()
    rows = _rows(profile, other)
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
        'chat': [as_json(m, profile, now) for m in page],
        'has_older': has_older,
        'newest': page[-1].id if page else 0,
        'now': now.isoformat(),
        'i_blocked': i_blocked,
        'presence': presence.of(other, hidden=i_blocked or logic.has_blocked(other, profile)),
        'max_length': MESSAGE_MAX_LENGTH,
        'dialogs': dialog_list(profile),
        'current': other.id,
        'pm_months': month_names(),
    })


def _reply_id(request):
    value = request.POST.get('reply_to', '')
    return int(value) if value.isdigit() else None


@login_required
@never_cache
def dialog_poll(request, username):
    profile = request.profile
    if logic.is_locked(profile):
        return JsonResponse({'locked': True, 'messages': []})
    other = other_profile(username)
    now = timezone.now()
    before = request.GET.get('before', '')
    if before.isdigit():
        # Older messages for the top of the dialog.
        page = list(_rows(profile, other).filter(id__lt=int(before)).order_by('-id')[:PAGE + 1])
        return JsonResponse({'locked': False, 'older': [as_json(m, profile, now) for m in reversed(page[:PAGE])],
                             'has_older': len(page) > PAGE})
    after = request.GET.get('after', '0')
    after = int(after) if after.isdigit() else 0
    rows = list(_rows(profile, other).filter(id__gt=after).order_by('id')[:PAGE])
    if any(row.recipient_id == profile.id and row.read_at is None for row in rows):
        logic.mark_read(profile, other)
    # Edited and deleted messages the page already shows (and the ones deleted here in another tab).
    changed = []
    since = parse_datetime(request.GET.get('since', '') or '')
    if since is not None and after:
        if timezone.is_naive(since):
            since = timezone.make_aware(since, dt_timezone.utc)
        # A little earlier than asked: a change saved while the last answer was being made is not lost (the page
        # draws a message that did not change only once).
        since -= timedelta(seconds=5)
        changed = [as_json(m, profile, now) for m in logic.in_dialog(profile, other).select_related('reply_to')
                   .filter(id__lte=after, changed__gte=since).order_by('id')[:PAGE]]
    delivered, read = logic.seen_upto(profile, other)
    hidden = UserBlock.objects.filter(Q(blocker=profile, blocked=other) | Q(blocker=other, blocked=profile)).exists()
    return JsonResponse({'locked': False, 'messages': [as_json(row, profile, now) for row in rows],
                         'changed': changed, 'now': now.isoformat(),
                         'delivered': delivered, 'read': read, 'presence': presence.of(other, hidden=hidden)})


@login_required
@require_POST
def dialog_send(request, username):
    """The same as posting the dialog form, for the page script: answers with the new message."""
    profile = request.profile
    other = other_profile(username)
    try:
        message = logic.send(profile, other, request.POST.get('text', ''), reply_to=_reply_id(request))
    except logic.MessageError as e:
        return error_json(e.code)
    return JsonResponse({'ok': True, 'message': as_json(message, profile)})


def own_message(request, pk):
    """A message of the person's dialogs that they still see."""
    profile = request.profile
    message = get_object_or_404(PrivateMessage.objects.select_related('sender__user', 'recipient__user', 'reply_to')
                                .filter(Q(sender=profile) | Q(recipient=profile)), pk=pk)
    if as_json(message, profile).get('gone'):
        raise Http404()
    return message


def _action(view):
    """POST only, JSON answers, closed during the person's olympiad."""
    @login_required
    @require_POST
    def wrapped(request, pk):
        if logic.is_locked(request.profile):
            return error_json('olympiad', 403)
        message = own_message(request, pk)
        try:
            return view(request, message)
        except logic.MessageError as e:
            return error_json(e.code)
    wrapped.__name__ = view.__name__
    return wrapped


@_action
def edit(request, message):
    logic.edit(request.profile, message, request.POST.get('text', ''))
    return JsonResponse({'ok': True, 'message': as_json(message, request.profile)})


@_action
def delete(request, message):
    logic.delete(request.profile, message, everyone=bool(request.POST.get('everyone')))
    return JsonResponse({'ok': True, 'message': as_json(message, request.profile)})


@_action
def forward(request, message):
    profile = request.profile
    names = [name for name in request.POST.getlist('to') if name][:logic.FORWARD_AT_ONCE]
    people = list(Profile.objects.select_related('user').filter(user__username__in=names))
    if not people:
        return error_json('empty')
    sent, failed = logic.forward(profile, message, people)
    return JsonResponse({'ok': bool(sent), 'sent': [m.recipient.user.username for m in sent],
                         'failed': {name: error_text(code) for name, code in failed.items()},
                         'error': error_text(next(iter(failed.values()))) if failed and not sent else ''})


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
    if wants_json(request):
        return JsonResponse({'ok': True})
    flash.success(request, _('Complaint sent.'))
    return HttpResponseRedirect(reverse('message_dialog', args=[message.sender.user.username]))
