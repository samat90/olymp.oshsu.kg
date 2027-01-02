"""Rules of private messages: who may write, how often, the lock during an olympiad, and what a person can do with
one message (answer, forward, edit, delete for oneself or for everyone)."""
from datetime import timedelta

from django.core.cache import cache
from django.db.models import Q, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from judge.models import ContestParticipation, PrivateMessage, UserBlock
from judge.utils.olympiads import TRAINING_TAG

LOCK_KEY = 'msg-lock:%d'
LOCK_TTL = 30
UNREAD_KEY = 'msg-unread:%d'
UNREAD_TTL = 300

PER_MINUTE = 20
PER_DAY = 300
NEW_DIALOGS_PER_DAY = 20
EDIT_WINDOW = timedelta(minutes=15)
FORWARD_AT_ONCE = 5


class MessageError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def running_olympiad(profile):
    """The olympiad the person takes part in right now, or None. Participants of every olympiad except a training
    neither write nor read messages until their own round ends, so nobody passes solutions by message."""
    key = LOCK_KEY % profile.id
    contest_id = cache.get(key)
    if contest_id is None:
        now = timezone.now()
        contest_id = 0
        live = (ContestParticipation.objects.filter(user=profile, virtual=ContestParticipation.LIVE,
                                                    contest__start_time__lte=now, contest__end_time__gt=now)
                .exclude(contest__tags__name=TRAINING_TAG)
                .select_related('contest'))
        for participation in live:
            if not participation.ended:
                contest_id = participation.contest_id
                break
        cache.set(key, contest_id, LOCK_TTL)
    if not contest_id:
        return None
    from judge.models import Contest
    return Contest.objects.filter(id=contest_id).first()


def is_locked(profile):
    return running_olympiad(profile) is not None


def forget_lock(profile_id):
    cache.delete(LOCK_KEY % profile_id)


def has_blocked(blocker, blocked):
    return UserBlock.objects.filter(blocker=blocker, blocked=blocked).exists()


def unread_count(profile):
    """Unread messages for the envelope in the header; none while the person is in a running olympiad."""
    if is_locked(profile):
        return 0
    key = UNREAD_KEY % profile.id
    value = cache.get(key)
    if value is None:
        # Sending a message drops this count, so the recipient's next page or poll comes here.
        deliver(profile)
        blocked = UserBlock.objects.filter(blocker=profile).values('blocked_id')
        value = (PrivateMessage.objects.filter(recipient=profile, read_at__isnull=True, deleted_at__isnull=True)
                 .exclude(sender_id__in=blocked).count())
        cache.set(key, value, UNREAD_TTL)
    return value


def forget_unread(profile_id):
    cache.delete(UNREAD_KEY % profile_id)


def deliver(profile):
    """The recipient's browser has heard of the messages written to them: two grey ticks for the senders. Not from
    the people they blocked, and not during their olympiad (unread_count does not come here then)."""
    blocked = UserBlock.objects.filter(blocker=profile).values('blocked_id')
    return (PrivateMessage.objects.filter(recipient=profile, delivered_at__isnull=True)
            .exclude(sender_id__in=blocked).update(delivered_at=timezone.now()))


def status(message):
    if message.read_at is not None:
        return 'read'
    if message.delivered_at is not None:
        return 'delivered'
    return 'sent'


def seen_upto(sender, recipient):
    """Ids of the newest delivered and the newest read message from sender to recipient (0 when none). Both only
    grow: delivering and reading take every earlier message of the dialog too."""
    rows = PrivateMessage.objects.filter(sender=sender, recipient=recipient).order_by('-id')

    def newest(**kwargs):
        return rows.filter(**kwargs).values_list('id', flat=True).first() or 0

    read = newest(read_at__isnull=False)
    delivered = max(read, newest(delivered_at__isnull=False))
    return delivered, read


def check_can_send(sender, recipient):
    """Raises MessageError with a code the page turns into words."""
    if sender.id == recipient.id:
        raise MessageError('self')
    if not recipient.user.is_active:
        raise MessageError('inactive')
    if sender.mute:
        raise MessageError('muted')
    if is_locked(sender):
        raise MessageError('olympiad')
    if has_blocked(recipient, sender):
        raise MessageError('blocked')
    now = timezone.now()
    sent = PrivateMessage.objects.filter(sender=sender)
    if sent.filter(created__gte=now - timedelta(minutes=1)).count() >= PER_MINUTE:
        raise MessageError('too_fast')
    if sent.filter(created__gte=now - timedelta(days=1)).count() >= PER_DAY:
        raise MessageError('day_limit')
    talked = PrivateMessage.objects.filter(Q(sender=sender, recipient=recipient) |
                                           Q(sender=recipient, recipient=sender)).exists()
    if not talked:
        started = (sent.filter(created__gte=now - timedelta(days=1)).values('recipient_id').distinct().count())
        if started >= NEW_DIALOGS_PER_DAY:
            raise MessageError('new_dialogs')


def clean_text(text):
    """Keeps line breaks, drops trailing spaces and control characters other than the line break."""
    text = str(text or '').replace('\r\n', '\n').replace('\r', '\n')
    text = ''.join(ch for ch in text if ch == '\n' or ch == '\t' or ch >= ' ')
    lines = [line.rstrip() for line in text.split('\n')]
    text = '\n'.join(lines).strip('\n').strip()
    # More than two empty lines in a row only push the dialog down.
    while '\n\n\n' in text:
        text = text.replace('\n\n\n', '\n\n')
    return text


def checked_text(text):
    from judge.models import MESSAGE_MAX_LENGTH
    text = clean_text(text)
    if not text:
        raise MessageError('empty')
    if len(text) > MESSAGE_MAX_LENGTH:
        raise MessageError('too_long')
    return text


def in_dialog(a, b):
    return PrivateMessage.objects.filter(Q(sender=a, recipient=b) | Q(sender=b, recipient=a))


def hidden_for(profile):
    """Messages the person deleted for themselves."""
    return Q(sender=profile, hidden_by_sender=True) | Q(recipient=profile, hidden_by_recipient=True)


def visible(profile, other):
    """The dialog as the person sees it."""
    return in_dialog(profile, other).exclude(hidden_for(profile))


def send(sender, recipient, text, reply_to=None, forwarded=False):
    text = checked_text(text)
    check_can_send(sender, recipient)
    if reply_to is not None:
        # Only a message of this dialog that is still there for both and for the writer.
        reply_to = (visible(sender, recipient).filter(id=getattr(reply_to, 'id', reply_to), deleted_at__isnull=True)
                    .first())
    message = PrivateMessage.objects.create(sender=sender, recipient=recipient, text=text, reply_to=reply_to,
                                            forwarded=forwarded)
    forget_unread(recipient.id)
    from judge.utils.webpush import message_pushed
    message_pushed(message)
    return message


def can_edit(message, now=None):
    return message.deleted_at is None and not message.forwarded and \
        (now or timezone.now()) - message.created < EDIT_WINDOW


def edit(profile, message, text):
    """The writer changes their message while EDIT_WINDOW lasts."""
    if message.sender_id != profile.id:
        raise MessageError('not_yours')
    if is_locked(profile):
        raise MessageError('olympiad')
    now = timezone.now()
    if not can_edit(message, now):
        raise MessageError('too_late')
    text = checked_text(text)
    if text != message.text:
        message.text = text
        message.edited_at = now
        message.changed = now
        message.save(update_fields=['text', 'edited_at', 'changed'])
    return message


def delete(profile, message, everyone=False):
    """For everyone: only the writer, and both then see «Сообщение удалено». For oneself: either side."""
    now = timezone.now()
    if everyone:
        if message.sender_id != profile.id:
            raise MessageError('not_yours')
        if message.deleted_at is None:
            message.deleted_at = now
            message.changed = now
            message.save(update_fields=['deleted_at', 'changed'])
            forget_unread(message.recipient_id)
        return message
    if message.sender_id == profile.id:
        message.hidden_by_sender = True
        fields = ['hidden_by_sender']
    elif message.recipient_id == profile.id:
        message.hidden_by_recipient = True
        fields = ['hidden_by_recipient']
    else:
        raise MessageError('not_yours')
    message.changed = now
    message.save(update_fields=fields + ['changed'])
    return message


def forward(profile, message, recipients):
    """The text goes as a new message to each recipient; (sent messages, {username: error code})."""
    if message.deleted_at is not None:
        raise MessageError('gone')
    sent, failed = [], {}
    for recipient in recipients[:FORWARD_AT_ONCE]:
        try:
            sent.append(send(profile, recipient, message.text, forwarded=True))
        except MessageError as e:
            failed[recipient.user.username] = e.code
    return sent, failed


def mark_read(profile, other):
    now = timezone.now()
    updated = (PrivateMessage.objects.filter(recipient=profile, sender=other, read_at__isnull=True)
               .update(read_at=now, delivered_at=Coalesce('delivered_at', Value(now))))
    if updated:
        forget_unread(profile.id)
    return updated


def dialogs(profile, limit=50):
    """The people the person writes with, newest first: (other profile id, last message, unread count)."""
    rows = (PrivateMessage.objects.filter(Q(sender=profile) | Q(recipient=profile)).exclude(hidden_for(profile))
            .order_by('-id').values('id', 'sender_id', 'recipient_id')[:2000])
    order = []
    last = {}
    for row in rows:
        other = row['recipient_id'] if row['sender_id'] == profile.id else row['sender_id']
        if other not in last:
            last[other] = row['id']
            order.append(other)
            if len(order) >= limit:
                break
    messages = {m.id: m for m in PrivateMessage.objects.filter(id__in=last.values())}
    unread = {}
    for sender_id in (PrivateMessage.objects.filter(recipient=profile, read_at__isnull=True, deleted_at__isnull=True,
                                                    sender_id__in=order)
                      .values_list('sender_id', flat=True)):
        unread[sender_id] = unread.get(sender_id, 0) + 1
    return [(other, messages[last[other]], unread.get(other, 0)) for other in order]
