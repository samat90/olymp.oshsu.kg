"""Private messages: sending, reading, limits, blocking, complaints, «в сети» and the lock during an olympiad."""
import json
import time
from datetime import datetime, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone, translation

from judge.models import ContestTag, Notification, PrivateMessage, Profile, UserBlock
from judge.models.tests.util import create_contest, create_contest_participation, create_user
from judge.utils import messages as logic, presence


class MessagesTest(TestCase):
    def setUp(self):
        cache.clear()
        self.ann = create_user(username='pm_ann')
        self.bob = create_user(username='pm_bob')
        self.client.force_login(self.ann)

    def send(self, to='pm_bob', text='Привет! Как ты решил задачу?'):
        return self.client.post(reverse('message_send', args=(to,)), {'text': text})

    def poll_counts(self):
        return self.client.get(reverse('notification_poll')).json()

    def test_send_read_and_badge(self):
        data = self.send().json()
        self.assertTrue(data['ok'])
        self.assertTrue(data['message']['mine'])
        self.client.force_login(self.bob)
        self.assertEqual(self.poll_counts()['messages'], 1)
        page = self.client.get(reverse('message_dialog', args=('pm_ann',)))
        self.assertContains(page, 'Как ты решил задачу?')
        self.assertEqual(self.poll_counts()['messages'], 0)
        self.assertIsNotNone(PrivateMessage.objects.get().read_at)

    def test_form_post_without_script(self):
        response = self.client.post(reverse('message_dialog', args=('pm_bob',)), {'text': 'Без скрипта'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(PrivateMessage.objects.get().text, 'Без скрипта')

    def test_text_is_escaped(self):
        self.send(text='<script>alert(1)</script>')
        page = self.client.get(reverse('message_dialog', args=('pm_bob',)))
        self.assertNotContains(page, '<script>alert(1)</script>')
        self.assertContains(page, '&lt;script&gt;alert(1)&lt;/script&gt;')

    def test_empty_long_and_self_are_refused(self):
        self.assertEqual(self.send(text='   \n  ').status_code, 400)
        self.assertEqual(self.send(text='я' * 2001).status_code, 400)
        self.assertEqual(self.send(to='pm_ann').status_code, 400)
        self.assertFalse(PrivateMessage.objects.exists())

    def test_blocked_sender_cannot_write(self):
        UserBlock.objects.create(blocker=self.bob.profile, blocked=self.ann.profile)
        response = self.send()
        self.assertEqual(response.status_code, 400)
        self.assertFalse(PrivateMessage.objects.exists())

    def test_block_and_unblock_from_the_dialog(self):
        self.client.force_login(self.bob)
        self.client.post(reverse('message_block', args=('pm_ann',)))
        self.assertTrue(UserBlock.objects.filter(blocker=self.bob.profile, blocked=self.ann.profile).exists())
        self.client.post(reverse('message_block', args=('pm_ann',)), {'undo': '1'})
        self.assertFalse(UserBlock.objects.exists())

    def test_minute_limit(self):
        for i in range(logic.PER_MINUTE):
            self.assertEqual(self.send(text='сообщение %d' % i).status_code, 200)
        self.assertEqual(self.send(text='лишнее').status_code, 400)

    def test_new_dialogs_a_day_are_limited_but_replies_are_not(self):
        for i in range(logic.NEW_DIALOGS_PER_DAY):
            create_user(username='pm_new%d' % i)
            self.assertEqual(self.send(to='pm_new%d' % i, text='привет').status_code, 200)
        PrivateMessage.objects.update(created=timezone.now() - timezone.timedelta(minutes=5))
        self.assertEqual(self.send(text='ещё один новый').status_code, 400)
        PrivateMessage.objects.create(sender=self.bob.profile, recipient=self.ann.profile, text='напиши мне')
        self.assertEqual(self.send(text='отвечаю').status_code, 200)

    def test_muted_user_cannot_write(self):
        self.ann.profile.mute = True
        self.ann.profile.save()
        self.assertEqual(self.send().status_code, 400)

    def test_report_reaches_administrators(self):
        root = create_user(username='pm_root', is_superuser=True, is_staff=True)
        message = PrivateMessage.objects.create(sender=self.bob.profile, recipient=self.ann.profile, text='грубость')
        self.client.post(reverse('message_report', args=(message.id,)))
        message.refresh_from_db()
        self.assertTrue(message.reported)
        note = Notification.objects.get(recipient=root.profile)
        self.assertEqual(note.kind, Notification.MESSAGE_REPORT)
        self.assertEqual(note.data, {'reporter': 'pm_ann', 'user': 'pm_bob'})
        # Only the recipient can report a message.
        self.client.force_login(self.bob)
        self.assertEqual(self.client.post(reverse('message_report', args=(message.id,))).status_code, 404)

    def test_poll_gives_new_messages_only(self):
        first = PrivateMessage.objects.create(sender=self.bob.profile, recipient=self.ann.profile, text='раз')
        PrivateMessage.objects.create(sender=self.bob.profile, recipient=self.ann.profile, text='два')
        data = self.client.get(reverse('message_poll', args=('pm_bob',)), {'after': first.id}).json()
        self.assertEqual([m['text'] for m in data['messages']], ['два'])
        self.assertFalse(data['messages'][0]['mine'])

    def test_inbox_lists_dialogs_with_unread(self):
        PrivateMessage.objects.create(sender=self.bob.profile, recipient=self.ann.profile, text='первое')
        PrivateMessage.objects.create(sender=self.bob.profile, recipient=self.ann.profile, text='последнее')
        page = self.client.get(reverse('message_inbox'))
        self.assertContains(page, 'pm_bob')
        self.assertContains(page, 'последнее')
        self.assertContains(page, '<span class="pm-count">2</span>', html=True)
        # The envelope in the header counts the same two unread messages.
        self.assertContains(page, 'data-badge="messages">2</b>')

    def test_big_dialog_count_is_short(self):
        PrivateMessage.objects.bulk_create([
            PrivateMessage(sender=self.bob.profile, recipient=self.ann.profile, text='сообщение %d' % i)
            for i in range(12)
        ])
        page = self.client.get(reverse('message_inbox'))
        self.assertContains(page, '<span class="pm-count">9+</span>', html=True)

    def test_dialog_count_is_round(self):
        with open('resources/messages/messages.css', encoding='utf-8') as f:
            css = f.read()
        rule = css[css.index('.pm-count {'):]
        rule = rule[:rule.index('}')]
        for part in ('height: 20px', 'border-radius: 10px', 'box-sizing: border-box'):
            self.assertIn(part, rule)

    def test_empty_inbox_card(self):
        page = self.client.get(reverse('message_inbox'))
        self.assertContains(page, 'class="nt-empty pm-none"')
        self.assertContains(page, 'fa-envelope-o')
        self.assertNotContains(page, 'class="pm-dialogs"')

    def test_profile_has_write_link_for_others_only(self):
        self.assertContains(self.client.get(reverse('user_page', args=('pm_bob',))),
                            reverse('message_dialog', args=('pm_bob',)))
        self.assertNotContains(self.client.get(reverse('user_page', args=('pm_ann',))),
                               reverse('message_dialog', args=('pm_ann',)))

    def ann_sees(self):
        self.client.force_login(self.ann)
        data = self.client.get(reverse('message_poll', args=('pm_bob',)), {'after': 0}).json()
        return data['delivered'], data['read'], [m['status'] for m in data['messages'] if m['mine']]

    def test_ticks_sent_delivered_read(self):
        first = self.send(text='раз').json()['message']
        self.assertEqual(first['status'], 'sent')
        self.assertEqual(self.ann_sees(), (0, 0, ['sent']))
        # Any page of the recipient, or the poll of an open page, delivers.
        self.client.force_login(self.bob)
        self.poll_counts()
        self.assertEqual(self.ann_sees(), (first['id'], 0, ['delivered']))
        second = self.send(text='два').json()['message']
        self.assertEqual(self.ann_sees(), (first['id'], 0, ['delivered', 'sent']))
        # Opening the dialog reads everything, the undelivered one too.
        self.client.force_login(self.bob)
        self.client.get(reverse('message_dialog', args=('pm_ann',)))
        self.assertEqual(self.ann_sees(), (second['id'], second['id'], ['read', 'read']))
        message = PrivateMessage.objects.get(id=second['id'])
        self.assertIsNotNone(message.delivered_at)
        self.assertEqual(message.delivered_at, message.read_at)

    def test_any_page_delivers(self):
        self.send()
        self.client.force_login(self.bob)
        self.client.get(reverse('user_page', args=('pm_bob',)))
        self.assertIsNotNone(PrivateMessage.objects.get().delivered_at)
        self.assertIsNone(PrivateMessage.objects.get().read_at)

    def test_reading_from_the_open_dialog_poll(self):
        message = self.send().json()['message']
        self.client.force_login(self.bob)
        self.client.get(reverse('message_poll', args=('pm_ann',)), {'after': message['id'] - 1})
        self.assertEqual(self.ann_sees()[1], message['id'])

    def test_blocked_sender_stays_undelivered(self):
        self.send()
        UserBlock.objects.create(blocker=self.bob.profile, blocked=self.ann.profile)
        self.client.force_login(self.bob)
        self.client.get(reverse('message_inbox'))
        self.assertIsNone(PrivateMessage.objects.get().delivered_at)
        self.client.post(reverse('message_block', args=('pm_ann',)), {'undo': '1'})
        self.poll_counts()
        self.assertIsNotNone(PrivateMessage.objects.get().delivered_at)

    def test_ticks_on_the_pages(self):
        self.send(text='раз')
        page = self.client.get(reverse('message_dialog', args=('pm_bob',)))
        self.assertContains(page, 'class="pm-tick pm-sent"')
        self.assertContains(page, 'aria-label="Sent"')
        self.assertContains(self.client.get(reverse('message_inbox')), 'class="pm-tick pm-sent"')
        self.client.force_login(self.bob)
        self.client.get(reverse('message_dialog', args=('pm_ann',)))
        page = self.client.get(reverse('message_dialog', args=('pm_ann',)))
        self.assertNotContains(page, 'pm-tick')
        self.client.force_login(self.ann)
        self.assertContains(self.client.get(reverse('message_dialog', args=('pm_bob',))), 'class="pm-tick pm-read"')
        self.assertContains(self.client.get(reverse('message_inbox')), 'class="pm-tick pm-read"')

    def test_old_messages_become_delivered(self):
        from importlib import import_module

        from django.apps import apps
        unread = PrivateMessage.objects.create(sender=self.bob.profile, recipient=self.ann.profile, text='старое')
        read = PrivateMessage.objects.create(sender=self.ann.profile, recipient=self.bob.profile, text='ответ',
                                             read_at=timezone.now())
        import_module('judge.migrations.0282_privatemessage_delivered').old_messages_delivered(apps, None)
        unread.refresh_from_db()
        read.refresh_from_db()
        self.assertEqual(unread.delivered_at, unread.created)
        self.assertEqual(read.delivered_at, read.read_at)

    def test_header_has_the_envelope(self):
        self.assertContains(self.client.get(reverse('message_inbox')), 'data-badge="messages"')


class MessageActionsTest(TestCase):
    """What a person can do with one message: answer, forward, edit, delete for oneself or for everyone, report."""

    def setUp(self):
        cache.clear()
        self.ann = create_user(username='ma_ann')
        self.bob = create_user(username='ma_bob')
        self.cat = create_user(username='ma_cat')
        self.client.force_login(self.ann)

    def write(self, sender, recipient, text='привет', **kwargs):
        return PrivateMessage.objects.create(sender=sender.profile, recipient=recipient.profile, text=text, **kwargs)

    def poll(self, other='ma_bob', **params):
        return self.client.get(reverse('message_poll', args=(other,)), params).json()

    def act(self, name, message, **data):
        return self.client.post(reverse(name, args=(message.id,)), data)

    def test_reply_keeps_the_quote(self):
        first = self.write(self.bob, self.ann, 'Когда олимпиада?')
        data = self.client.post(reverse('message_send', args=('ma_bob',)),
                                {'text': 'В субботу', 'reply_to': first.id}).json()
        self.assertEqual(data['message']['reply'], {'id': first.id, 'mine': False, 'deleted': False,
                                                    'text': 'Когда олимпиада?'})
        self.assertEqual(PrivateMessage.objects.get(id=data['message']['id']).reply_to_id, first.id)
        # Bob sees his own message in the quote.
        self.client.force_login(self.bob)
        reply = self.poll('ma_ann', after=first.id)['messages'][0]['reply']
        self.assertTrue(reply['mine'])

    def test_reply_to_another_dialog_is_dropped(self):
        other = self.write(self.cat, self.bob, 'чужое')
        data = self.client.post(reverse('message_send', args=('ma_bob',)),
                                {'text': 'ответ', 'reply_to': other.id}).json()
        self.assertTrue(data['ok'])
        self.assertNotIn('reply', data['message'])
        self.assertIsNone(PrivateMessage.objects.get(id=data['message']['id']).reply_to_id)

    def test_edit_own_message_while_the_window_lasts(self):
        mine = self.write(self.ann, self.bob, 'опечтка')
        data = self.poll(after=0)
        self.assertIn('edit_until', data['messages'][0])
        since = data['now']
        answer = self.act('message_edit', mine, text='опечатка').json()
        self.assertTrue(answer['ok'])
        self.assertTrue(answer['message']['edited'])
        mine.refresh_from_db()
        self.assertEqual(mine.text, 'опечатка')
        self.assertIsNotNone(mine.edited_at)
        # The other side learns it from the poll of the open dialog.
        self.client.force_login(self.bob)
        changed = self.poll('ma_ann', after=mine.id, since=since)['changed']
        self.assertEqual([(m['id'], m['text'], m['edited']) for m in changed], [(mine.id, 'опечатка', True)])

    def test_edit_is_refused_for_others_late_and_empty(self):
        theirs = self.write(self.bob, self.ann, 'их')
        self.assertEqual(self.act('message_edit', theirs, text='моё').status_code, 400)
        old = self.write(self.ann, self.bob, 'старое')
        late = timezone.now() - logic.EDIT_WINDOW - timedelta(seconds=1)
        PrivateMessage.objects.filter(id=old.id).update(created=late)
        self.assertEqual(self.act('message_edit', old, text='новое').status_code, 400)
        self.assertNotIn('edit_until', self.poll(after=theirs.id)['messages'][0])
        fresh = self.write(self.ann, self.bob, 'свежее')
        self.assertEqual(self.act('message_edit', fresh, text='   ').status_code, 400)
        self.assertEqual(PrivateMessage.objects.get(id=fresh.id).text, 'свежее')

    def test_delete_for_everyone(self):
        mine = self.write(self.ann, self.bob, 'секрет')
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(reverse('notification_poll')).json()['messages'], 1)
        # Only the writer can.
        self.assertEqual(self.act('message_delete', mine, everyone='1').status_code, 400)
        self.client.force_login(self.ann)
        answer = self.act('message_delete', mine, everyone='1').json()
        self.assertTrue(answer['message']['deleted'])
        self.assertEqual(answer['message']['text'], '')
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(reverse('notification_poll')).json()['messages'], 0)
        seen = self.poll('ma_ann', after=0)['messages'][0]
        self.assertEqual((seen['deleted'], seen['text']), (True, ''))
        page = self.client.get(reverse('message_dialog', args=('ma_ann',)))
        self.assertNotContains(page, 'секрет')
        self.assertContains(self.client.get(reverse('message_inbox')), 'pm-last-gone')
        # The administrators still see what was written.
        self.assertEqual(PrivateMessage.objects.get(id=mine.id).text, 'секрет')

    def test_quote_of_a_deleted_message(self):
        first = self.write(self.ann, self.bob, 'было')
        reply = self.write(self.bob, self.ann, 'ответ', reply_to=first)
        self.act('message_delete', first, everyone='1')
        quote = [m for m in self.poll(after=0)['messages'] if m['id'] == reply.id][0]['reply']
        self.assertEqual((quote['deleted'], quote['text']), (True, ''))

    def test_delete_for_me_only(self):
        theirs = self.write(self.bob, self.ann, 'первое')
        last = self.write(self.bob, self.ann, 'второе')
        since = self.poll(after=0)['now']
        answer = self.act('message_delete', last).json()
        self.assertEqual(answer['message'], {'id': last.id, 'gone': True})
        data = self.poll(after=last.id, since=since)
        self.assertEqual(data['messages'], [])
        self.assertEqual(data['changed'], [{'id': last.id, 'gone': True}])
        self.assertEqual([m['id'] for m in self.poll(after=0)['messages']], [theirs.id])
        inbox = self.client.get(reverse('message_inbox'))
        self.assertContains(inbox, 'первое')
        self.assertNotContains(inbox, 'второе')
        # Gone for me: no more actions on it.
        self.assertEqual(self.act('message_delete', last).status_code, 404)
        # Bob still has both.
        self.client.force_login(self.bob)
        self.assertEqual(len(self.poll('ma_ann', after=0)['messages']), 2)

    def test_strangers_cannot_touch_a_message(self):
        message = self.write(self.bob, self.cat, 'не твоё')
        for name in ('message_edit', 'message_delete', 'message_forward'):
            self.assertEqual(self.act(name, message, text='x', to='ma_bob').status_code, 404)
        self.assertEqual(self.client.get(reverse('message_delete', args=(message.id,))).status_code, 405)

    def test_forward_to_several(self):
        message = self.write(self.bob, self.ann, 'задача на завтра')
        UserBlock.objects.create(blocker=self.cat.profile, blocked=self.ann.profile)
        dan = create_user(username='ma_dan')
        answer = self.act('message_forward', message, to=['ma_dan', 'ma_cat']).json()
        self.assertTrue(answer['ok'])
        self.assertEqual(answer['sent'], ['ma_dan'])
        self.assertEqual(list(answer['failed']), ['ma_cat'])
        copy = PrivateMessage.objects.get(recipient=dan.profile)
        self.assertEqual((copy.sender_id, copy.text, copy.forwarded), (self.ann.profile.id, 'задача на завтра', True))
        self.client.force_login(dan)
        seen = self.poll('ma_ann', after=0)['messages'][0]
        self.assertTrue(seen['forwarded'])
        # A forwarded message is not edited as one's own words.
        self.client.force_login(self.ann)
        self.assertEqual(self.act('message_edit', copy, text='другое').status_code, 400)

    def test_deleted_message_is_not_forwarded(self):
        message = self.write(self.ann, self.bob, 'x')
        self.act('message_delete', message, everyone='1')
        self.assertEqual(self.act('message_forward', message, to='ma_cat').status_code, 400)
        self.assertFalse(PrivateMessage.objects.filter(recipient=self.cat.profile).exists())

    def test_report_answers_json_for_the_menu(self):
        message = self.write(self.bob, self.ann, 'грубость')
        response = self.client.post(reverse('message_report', args=(message.id,)), HTTP_ACCEPT='application/json')
        self.assertEqual(response.json(), {'ok': True})
        self.assertTrue(PrivateMessage.objects.get(id=message.id).reported)
        self.assertTrue(self.poll(after=0)['messages'][0]['reported'])

    def test_older_messages_come_in_pages(self):
        PrivateMessage.objects.bulk_create([PrivateMessage(sender=self.bob.profile, recipient=self.ann.profile,
                                                           text='m%d' % i) for i in range(60)])
        ids = list(PrivateMessage.objects.order_by('id').values_list('id', flat=True))
        page = self.client.get(reverse('message_dialog', args=('ma_bob',)))
        self.assertEqual([m['id'] for m in page.context['chat']], ids[10:])
        self.assertTrue(page.context['has_older'])
        data = self.poll(before=ids[10])
        self.assertEqual([m['id'] for m in data['older']], ids[:10])
        self.assertFalse(data['has_older'])

    def test_dialog_page_has_the_list_and_the_menu_words(self):
        self.write(self.bob, self.ann, 'привет')
        self.write(self.cat, self.ann, 'здравствуй')
        page = self.client.get(reverse('message_dialog', args=('ma_bob',)))
        self.assertContains(page, 'data-user="ma_cat"')
        self.assertContains(page, 'pm-dialog pm-current')
        self.assertContains(page, '"delete_all": "Delete for everyone"')
        self.assertNotContains(page, 'class="pm-report"')
        part = self.client.get(reverse('message_inbox'), {'part': 'list'})
        self.assertContains(part, 'data-user="ma_bob"')
        self.assertNotContains(part, 'data-badge')

    def test_words_of_the_dialog_in_every_language(self):
        self.write(self.bob, self.ann, 'привет')
        expect = {'ru': ('Удалить у всех', '"day": "{day} {month}"', 'декабря'),
                  'ky': ('Баарында өчүрүү', '"day": "{day}-{month}"', 'декабрь'),
                  'en': ('Delete for everyone', '"day": "{month} {day}"', 'December')}
        for language, words in expect.items():
            self.client.cookies['django_language'] = language
            page = self.client.get(reverse('message_dialog', args=('ma_bob',)), HTTP_ACCEPT_LANGUAGE=language)
            for word in words:
                self.assertContains(page, word if word.isascii() else json.dumps(word)[1:-1], msg_prefix=language)

    def test_actions_close_during_an_olympiad(self):
        message = self.write(self.ann, self.bob, 'x')
        contest = create_contest(key='malive', name='Тур', start_time=timezone.now() - timedelta(hours=1),
                                 end_time=timezone.now() + timedelta(hours=1), is_visible=True)
        create_contest_participation(contest=contest, user=self.ann.profile)
        logic.forget_lock(self.ann.profile.id)
        self.assertEqual(self.act('message_delete', message, everyone='1').status_code, 403)
        self.assertEqual(self.act('message_edit', message, text='y').status_code, 403)
        self.assertEqual(self.client.get(reverse('message_inbox'), {'part': 'list'}).status_code, 403)
        self.assertIsNone(PrivateMessage.objects.get(id=message.id).deleted_at)


class PresenceTest(TestCase):
    """«В сети» and «был(а) в сети» in the header of a dialog."""

    def setUp(self):
        cache.clear()
        self.ann = create_user(username='pr_ann')
        self.bob = create_user(username='pr_bob')

    def bob_as_ann_sees(self):
        self.client.force_login(self.ann)
        return self.client.get(reverse('message_poll', args=('pr_bob',))).json()['presence']

    def test_any_request_is_online(self):
        self.client.force_login(self.bob)
        self.client.get(reverse('message_inbox'))
        self.assertEqual(self.bob_as_ann_sees(), {'online': True, 'text': 'online'})

    def test_hidden_page_says_away_and_comes_back(self):
        self.client.force_login(self.bob)
        self.client.get(reverse('message_inbox'))
        self.assertEqual(self.client.post(reverse('online_presence'), {'state': 'away'}).status_code, 204)
        seen = self.bob_as_ann_sees()
        self.assertFalse(seen['online'])
        self.assertTrue(seen['text'].startswith('last seen today at '))
        self.client.force_login(self.bob)
        self.client.post(reverse('online_presence'), {'state': 'here'})
        self.assertTrue(self.bob_as_ann_sees()['online'])

    def test_away_stays_after_its_own_request(self):
        """The beacon itself is a signed-in request: it must not put the person back online."""
        self.client.force_login(self.bob)
        self.client.post(reverse('online_presence'), {'state': 'here'})
        self.client.post(reverse('online_presence'), {'state': 'away'})
        self.assertFalse(presence.state(self.bob.profile)[0])

    def test_next_page_after_away_is_online_at_once(self):
        self.client.force_login(self.bob)
        self.client.get(reverse('message_inbox'))
        self.client.post(reverse('online_presence'), {'state': 'away'})
        self.client.get(reverse('message_inbox'))
        self.assertTrue(presence.state(self.bob.profile)[0])

    def test_silence_ends_online(self):
        presence.touch(self.bob.id)
        later = time.time() + presence.WINDOW + 1
        self.assertFalse(presence.state(self.bob.profile, now=later)[0])
        self.assertTrue(presence.state(self.bob.profile)[0])

    def test_without_a_record_the_last_access_counts(self):
        Profile.objects.filter(id=self.bob.profile.id).update(last_access=timezone.now() - timedelta(days=3))
        self.bob.profile.refresh_from_db()
        online, seen = presence.state(self.bob.profile)
        self.assertFalse(online)
        self.assertEqual(seen, self.bob.profile.last_access)

    def test_words_and_time_zone(self):
        tz = ZoneInfo('Asia/Bishkek')
        now = datetime(2026, 12, 31, 20, 0, tzinfo=tz)
        with timezone.override(tz), translation.override('ru'):
            self.assertEqual(presence.label(True, None, now), 'в сети')
            self.assertEqual(presence.label(False, datetime(2026, 12, 31, 8, 5, tzinfo=dt_timezone.utc), now),
                             'был(а) сегодня в 14:05')
            self.assertEqual(presence.label(False, datetime(2026, 12, 30, 22, 10, tzinfo=tz), now),
                             'был(а) вчера в 22:10')
            self.assertEqual(presence.label(False, datetime(2026, 12, 28, 9, 0, tzinfo=tz), now),
                             'был(а) 28.12.2026 в 09:00')
            # 17:30 UTC is 23:30 of that day in Bishkek.
            self.assertEqual(presence.label(False, datetime(2026, 12, 30, 17, 30, tzinfo=dt_timezone.utc), now),
                             'был(а) вчера в 23:30')
        with timezone.override(tz), translation.override('ky'):
            self.assertEqual(presence.label(True, None, now), 'онлайн')
            self.assertEqual(presence.label(False, datetime(2026, 12, 30, 22, 10, tzinfo=tz), now),
                             'акыркы жолу кечээ саат 22:10')
        with timezone.override(tz), translation.override('en'):
            self.assertEqual(presence.label(False, datetime(2026, 12, 28, 9, 0, tzinfo=tz), now),
                             'last seen 28.12.2026 at 09:00')

    def test_blocking_hides_it_both_ways(self):
        presence.touch(self.bob.id)
        block = UserBlock.objects.create(blocker=self.ann.profile, blocked=self.bob.profile)
        self.assertEqual(self.bob_as_ann_sees(), {'online': False, 'text': ''})
        block.delete()
        UserBlock.objects.create(blocker=self.bob.profile, blocked=self.ann.profile)
        self.assertEqual(self.bob_as_ann_sees(), {'online': False, 'text': ''})
        page = self.client.get(reverse('message_dialog', args=('pr_bob',)))
        self.assertContains(page, 'id="pm-presence" hidden')

    def test_header_line_and_menu(self):
        presence.touch(self.bob.id)
        self.client.force_login(self.ann)
        page = self.client.get(reverse('message_dialog', args=('pr_bob',)))
        self.assertContains(page, '<span class="pm-presence pm-online" id="pm-presence">online</span>', html=False)
        self.assertContains(page, 'id="pm-menu-list" role="menu" hidden')
        self.assertContains(page, reverse('message_block', args=('pr_bob',)))
        self.assertContains(page, reverse('online_presence'))

    def test_guest_and_get_change_nothing(self):
        self.assertEqual(self.client.post(reverse('online_presence'), {'state': 'here'}).status_code, 204)
        self.assertEqual(self.client.get(reverse('online_presence')).status_code, 405)

    def test_impersonation_is_not_presence(self):
        from judge.views.online import presence_ping
        request = RequestFactory().post('/', {'state': 'here'})
        request.user = self.bob
        request.user.is_impersonate = True
        presence_ping(request)
        self.assertIsNone(cache.get(presence.KEY % self.bob.id))


class OlympiadLockTest(TestCase):
    def setUp(self):
        cache.clear()
        now = timezone.now()
        self.player = create_user(username='lk_player')
        self.friend = create_user(username='lk_friend')
        self.contest = create_contest(key='lkx', name='Тур', start_time=now - timezone.timedelta(hours=1),
                                      end_time=now + timezone.timedelta(hours=1), is_visible=True)
        self.participation = create_contest_participation(contest=self.contest, user=self.player.profile)
        self.client.force_login(self.player)

    def test_participant_can_neither_read_nor_write(self):
        PrivateMessage.objects.create(sender=self.friend.profile, recipient=self.player.profile, text='ответ: 42')
        self.assertEqual(self.client.get(reverse('message_inbox')).status_code, 403)
        page = self.client.get(reverse('message_dialog', args=('lk_friend',)))
        self.assertEqual(page.status_code, 403)
        self.assertNotContains(page, 'ответ: 42', status_code=403)
        self.assertTrue(self.client.get(reverse('message_poll', args=('lk_friend',))).json()['locked'])
        self.assertEqual(self.client.post(reverse('message_send', args=('lk_friend',)), {'text': 'помоги'})
                         .status_code, 400)
        self.assertEqual(self.client.get(reverse('notification_poll')).json()['messages'], 0)
        self.assertIsNone(PrivateMessage.objects.get().read_at)

    def test_messages_to_a_participant_wait(self):
        self.client.force_login(self.friend)
        self.assertEqual(self.client.post(reverse('message_send', args=('lk_player',)), {'text': 'удачи'})
                         .status_code, 200)
        # Not delivered while the round goes on: one grey tick for the friend.
        self.client.force_login(self.player)
        self.client.get(reverse('notification_poll'))
        self.client.get(reverse('user_page', args=('lk_player',)))
        self.assertIsNone(PrivateMessage.objects.get().delivered_at)

    def test_open_again_after_the_round(self):
        self.contest.end_time = timezone.now() - timezone.timedelta(minutes=1)
        self.contest.save()
        cache.clear()
        self.assertEqual(self.client.get(reverse('message_inbox')).status_code, 200)

    def test_olympiad_without_the_tab_watch_locks_too(self):
        self.contest.anticheat_enabled = False
        self.contest.save()
        cache.clear()
        self.assertEqual(self.client.get(reverse('message_inbox')).status_code, 403)

    def test_training_does_not_lock(self):
        self.contest.tags.add(ContestTag.objects.get_or_create(name='training', defaults={'color': '#1d8a5c'})[0])
        cache.clear()
        self.assertEqual(self.client.get(reverse('message_inbox')).status_code, 200)
        self.assertEqual(self.client.post(reverse('message_send', args=('lk_friend',)), {'text': 'привет'})
                         .status_code, 200)

    def test_jury_is_not_locked(self):
        jury = create_user(username='lk_jury')
        self.contest.authors.add(jury.profile)
        self.client.force_login(jury)
        self.assertEqual(self.client.get(reverse('message_inbox')).status_code, 200)
