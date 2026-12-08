"""The admin explorer of users' compiler files."""
import io
import json
import zipfile

from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import Permission
from django.test import Client, TestCase
from django.urls import reverse

from judge.models import Judge, Language, WorkspaceFile
from judge.models.tests.util import create_user


def make_staff(username, *codenames, superuser=False):
    user = create_user(username=username)
    user.is_staff = True
    user.is_superuser = superuser
    user.save()
    user.user_permissions.set(Permission.objects.filter(content_type__app_label='judge', codename__in=codenames))
    return user


class ExplorerTestCase(TestCase):
    fixtures = ['language_small.json']

    def setUp(self):
        judge = Judge.objects.create(name='uf_judge', auth_key='k' * 20, online=True)
        judge.runtimes.set(Language.objects.all())
        self.student = create_user(username='uf_student')
        self.other = create_user(username='uf_other')
        self.admin = make_staff('uf_admin', superuser=True)
        self.folder = self.make(self.student, 'lab', is_folder=True)
        self.file = self.make(self.student, 'a.py', parent=self.folder, language='PY3', content='print("<hi>")')
        self.big = self.make(self.other, 'big.cpp', language='CPP17', content='x' * 5000)
        self.client.force_login(self.admin)

    def make(self, user, name, **kwargs):
        return WorkspaceFile.objects.create(owner=user.profile, name=name, **kwargs)

    def listing(self, **params):
        response = self.client.get(reverse('admin_user_files_list'), params)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def names(self, **params):
        return [item['name'] for item in self.listing(**params)['items']]

    def post(self, name, data, *args, client=None):
        response = (client or self.client).post(reverse(name, args=args), json.dumps(data),
                                                content_type='application/json')
        return response, (response.json() if response['Content-Type'].startswith('application/json') else None)


class ExplorerAccessTest(ExplorerTestCase):
    READ = (('admin_user_files', ()), ('admin_user_files_list', ()), ('admin_user_files_folders', ()),
            ('admin_user_files_download', ()))
    WRITE = ('admin_user_files_create', 'admin_user_files_delete')
    ITEM_WRITE = ('admin_user_files_save', 'admin_user_files_rename', 'admin_user_files_move')

    def statuses(self, client):
        out = [client.get(reverse(name, args=args)).status_code for name, args in self.READ]
        out.append(client.get(reverse('admin_user_files_item', args=[self.file.id])).status_code)
        out += [self.post(name, {}, client=client)[0].status_code for name in self.WRITE]
        out += [self.post(name, {}, self.file.id, client=client)[0].status_code for name in self.ITEM_WRITE]
        return out

    def test_signed_out_and_ordinary_users_are_sent_away(self):
        self.assertEqual(set(self.statuses(Client())), {302})
        client = Client()
        client.force_login(self.student)
        self.assertEqual(set(self.statuses(client)), {302})

    def test_staff_without_permission_is_refused(self):
        client = Client()
        client.force_login(make_staff('uf_staff'))
        self.assertEqual(set(self.statuses(client)), {403})

    def test_view_permission_reads_but_changes_nothing(self):
        client = Client()
        client.force_login(make_staff('uf_viewer', 'view_workspacefile'))
        self.assertEqual(client.get(reverse('admin_user_files')).status_code, 200)
        self.assertEqual(client.get(reverse('admin_user_files_item', args=[self.file.id])).status_code, 200)
        for name, data, args in (('admin_user_files_create', {'user': 'uf_student', 'name': 'n.py'}, ()),
                                 ('admin_user_files_delete', {'ids': [self.file.id], 'confirm': True}, ()),
                                 ('admin_user_files_save', {'content': 'x'}, (self.file.id,)),
                                 ('admin_user_files_rename', {'name': 'n.py'}, (self.file.id,)),
                                 ('admin_user_files_move', {'parent': None}, (self.file.id,))):
            self.assertEqual(self.post(name, data, *args, client=client)[0].status_code, 403, name)
        self.file.refresh_from_db()
        self.assertEqual((self.file.name, self.file.parent_id), ('a.py', self.folder.id))

    def test_writes_need_the_csrf_token_and_post(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        response, _ = self.post('admin_user_files_delete', {'ids': [self.file.id], 'confirm': True}, client=client)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.get(reverse('admin_user_files_delete')).status_code, 405)
        self.assertTrue(WorkspaceFile.objects.filter(id=self.file.id).exists())


class ExplorerReadTest(ExplorerTestCase):
    def test_page_names_the_users_and_keeps_the_chosen_one(self):
        response = self.client.get(reverse('admin_user_files') + '?user=uf_student')
        self.assertContains(response, 'uf_other')
        self.assertContains(response, 'value="uf_student"')

    def test_list_shows_paths_sizes_and_totals(self):
        data = self.listing()
        items = {item['name']: item for item in data['items']}
        self.assertEqual(set(items), {'lab', 'a.py', 'big.cpp'})
        self.assertEqual(items['a.py']['path'], 'lab/a.py')
        self.assertEqual(items['a.py']['owner'], 'uf_student')
        self.assertEqual(items['big.cpp']['size'], 5000)
        self.assertEqual(items['lab']['size'], len('print("<hi>")'))
        self.assertEqual(data['total'], 3)
        self.assertEqual(data['stats'], {'users': 2, 'files': 2, 'folders': 1, 'size': 5000 + len('print("<hi>")')})

    def test_search_and_filters(self):
        self.assertEqual(self.names(q='BIG'), ['big.cpp'])
        self.assertEqual(self.names(type='PY3'), ['a.py'])
        self.assertEqual(self.names(type='folder'), ['lab'])
        # A chosen user is browsed folder by folder; search and type look through all of that user's files.
        self.assertEqual(self.names(user='uf_student'), ['lab'])
        self.assertEqual(self.names(user='uf_student', folder=self.folder.id), ['a.py'])
        self.assertEqual(self.names(user='uf_student', q='a.p'), ['a.py'])
        crumbs = self.listing(folder=self.folder.id)['crumbs']
        self.assertEqual(crumbs, [{'id': self.folder.id, 'name': 'lab'}])
        self.assertEqual(self.client.get(reverse('admin_user_files_list'), {'user': 'nobody'}).status_code, 404)
        self.assertEqual(self.client.get(reverse('admin_user_files_list'), {'folder': 'x'}).status_code, 404)

    def test_sorting(self):
        self.assertEqual(self.names(sort='name', dir='asc'), ['a.py', 'big.cpp', 'lab'])
        self.assertEqual(self.names(sort='size', dir='desc')[0], 'big.cpp')
        self.assertEqual(self.names(sort='user', dir='asc')[0], 'big.cpp')
        self.assertEqual(self.names(sort='modified', dir='desc')[0], 'big.cpp')
        self.assertEqual(len(self.names(sort='content', dir='sideways')), 3)

    def test_pages_for_endless_scrolling(self):
        first = self.listing(sort='name', dir='asc', limit=2)
        self.assertTrue(first['more'])
        second = self.listing(sort='name', dir='asc', limit=2, offset=2)
        self.assertFalse(second['more'])
        self.assertEqual([i['name'] for i in first['items'] + second['items']], ['a.py', 'big.cpp', 'lab'])

    def test_preview(self):
        data = self.client.get(reverse('admin_user_files_item', args=[self.file.id])).json()
        self.assertEqual(data['content'], 'print("<hi>")')
        self.assertEqual(data['item']['path'], 'lab/a.py')
        self.assertFalse(data['binary'])
        self.assertEqual(self.client.get(reverse('admin_user_files_item', args=[0])).status_code, 404)

    def test_folders_of_one_user(self):
        data = self.client.get(reverse('admin_user_files_folders'), {'user': 'uf_student'}).json()
        self.assertEqual(data['folders'], [{'id': self.folder.id, 'path': 'lab'}])

    def test_download_one_file(self):
        response = self.client.get(reverse('admin_user_files_download'), {'ids': self.file.id})
        self.assertEqual(response.content, b'print("<hi>")')
        self.assertIn('attachment', response['Content-Disposition'])

    def test_download_many_as_zip(self):
        response = self.client.get(reverse('admin_user_files_download'),
                                   {'ids': '%d,%d' % (self.folder.id, self.big.id)})
        names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
        self.assertIn('uf_student/lab/a.py', names)
        self.assertIn('uf_other/big.cpp', names)

    def test_download_all_of_a_user(self):
        response = self.client.get(reverse('admin_user_files_download'), {'user': 'uf_student'})
        names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
        self.assertIn('uf_student/lab/a.py', names)
        self.assertNotIn('uf_other/big.cpp', names)
        self.assertEqual(self.client.get(reverse('admin_user_files_download'), {'ids': 'x'}).status_code, 404)

    def test_zip_paths_cannot_leave_the_archive(self):
        evil = self.make(self.other, '..', is_folder=True)
        self.make(self.other, '../../x', parent=evil, content='x')
        response = self.client.get(reverse('admin_user_files_download'), {'user': 'uf_other'})
        for name in zipfile.ZipFile(io.BytesIO(response.content)).namelist():
            self.assertNotIn('..', name.split('/'), name)


class ExplorerWriteTest(ExplorerTestCase):
    def test_create_file_and_folder(self):
        _, folder = self.post('admin_user_files_create', {'user': 'uf_other', 'name': 'new', 'folder': True})
        self.assertTrue(folder['ok'])
        _, file = self.post('admin_user_files_create', {'user': 'uf_other', 'name': 'm.py',
                                                        'parent': folder['item']['id']})
        self.assertTrue(file['ok'])
        created = WorkspaceFile.objects.get(id=file['item']['id'])
        self.assertEqual((created.owner, created.language, created.parent.name), (self.other.profile, 'PY3', 'new'))
        self.assertTrue(LogEntry.objects.filter(user=self.admin, object_id=str(created.id)).exists())

    def test_create_refuses_bad_input(self):
        for data in ({'user': 'uf_student', 'name': '../x'}, {'user': 'uf_student', 'name': 'a/b'},
                     {'user': 'uf_student', 'name': 'a.py', 'parent': self.folder.id},
                     {'user': 'uf_student', 'name': 'big.txt', 'content': 'x' * 70000}):
            response, result = self.post('admin_user_files_create', data)
            self.assertEqual(response.status_code, 400, data)
            self.assertFalse(result['ok'])
        # Another user's folder is not a place for this user's file.
        response, _ = self.post('admin_user_files_create', {'user': 'uf_other', 'name': 'c.py',
                                                            'parent': self.folder.id})
        self.assertEqual(response.status_code, 404)

    def test_edit_content(self):
        _, result = self.post('admin_user_files_save', {'content': 'print(2)'}, self.file.id)
        self.assertTrue(result['ok'])
        self.file.refresh_from_db()
        self.assertEqual(self.file.content, 'print(2)')
        response, _ = self.post('admin_user_files_save', {'content': 'x' * 70000}, self.file.id)
        self.assertEqual(response.status_code, 400)
        response, _ = self.post('admin_user_files_save', {'content': 'x'}, self.folder.id)
        self.assertEqual(response.status_code, 404)

    def test_rename(self):
        _, result = self.post('admin_user_files_rename', {'name': 'main.cpp'}, self.file.id)
        self.assertEqual((result['item']['name'], result['item']['language']), ('main.cpp', 'CPP17'))
        response, _ = self.post('admin_user_files_rename', {'name': '..'}, self.file.id)
        self.assertEqual(response.status_code, 400)

    def test_move(self):
        _, result = self.post('admin_user_files_move', {'parent': None}, self.file.id)
        self.assertTrue(result['ok'])
        self.file.refresh_from_db()
        self.assertIsNone(self.file.parent_id)
        _, result = self.post('admin_user_files_move', {'parent': self.folder.id}, self.file.id)
        self.assertTrue(result['ok'])
        response, _ = self.post('admin_user_files_move', {'parent': self.folder.id}, self.folder.id)
        self.assertEqual(response.status_code, 400)
        response, _ = self.post('admin_user_files_move', {'parent': self.folder.id}, self.big.id)
        self.assertEqual(response.status_code, 404)

    def test_delete_asks_first(self):
        ids = [self.folder.id, self.file.id, self.big.id]
        _, preview = self.post('admin_user_files_delete', {'ids': ids})
        self.assertEqual((preview['files'], preview['folders'], preview['users']), (2, 1, 2))
        self.assertIn('uf_student/lab', preview['names'])
        self.assertEqual(WorkspaceFile.objects.count(), 3)
        # Only the real boolean confirms.
        self.post('admin_user_files_delete', {'ids': ids, 'confirm': 'false'})
        self.assertEqual(WorkspaceFile.objects.count(), 3)

        _, result = self.post('admin_user_files_delete', {'ids': [self.folder.id], 'confirm': True})
        self.assertEqual(result['deleted'], 2)
        self.assertEqual(list(WorkspaceFile.objects.values_list('name', flat=True)), ['big.cpp'])
        self.assertEqual(LogEntry.objects.filter(user=self.admin).count(), 1)

    def test_delete_needs_ids(self):
        for data in ({}, {'ids': []}, {'ids': 'all'}, {'ids': ['x']}):
            response, _ = self.post('admin_user_files_delete', data)
            self.assertEqual(response.status_code, 400, data)
        self.assertEqual(WorkspaceFile.objects.count(), 3)
