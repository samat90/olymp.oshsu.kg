"""The admin explorer «Файлы пользователей»: the compiler files of every user.

Reading needs the view permission on workspace files, creating, changing and deleting need add, change
and delete. Files stay with their owner: a move goes only into a folder of the same user.
"""
import io
import re
import zipfile
from collections import defaultdict
from functools import wraps

from django.contrib.admin.models import ADDITION, CHANGE, DELETION, LogEntry
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Count, F, Func, IntegerField, Q, Sum
from django.db.models.functions import Lower
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_POST

from judge.models import Profile, WorkspaceFile
from judge.models.workspace import MAX_DEPTH, MAX_FILES_PER_USER
from judge.utils import activity, roles
from judge.utils.languages import FILE_LANGUAGES
from judge.views.workspace import available_languages, clean_name, file_bytes, language_for_name, read_json, size_limit

PAGE_SIZE = 50
PREVIEW_LIMIT = 200_000
MAX_SELECTION = 500
USERS_IN_FILTER = 3000
NAMES_IN_CONFIRMATION = 10


class OctetLength(Func):
    """Size in bytes of the stored text."""
    function = 'OCTET_LENGTH'
    output_field = IntegerField()


SORT_FIELDS = {
    'name': Lower('name'),
    'size': OctetLength('content'),
    'modified': F('modified'),
    'user': Lower('owner__user__username'),
}


def explorer_view(permission):
    """Developers only (judge/utils/roles.py), and only with the permission on workspace files."""
    def decorate(view):
        @staff_member_required
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if not roles.is_developer(request.user) or \
                    not request.user.has_perm('judge.%s_workspacefile' % permission):
                raise PermissionDenied()
            return view(request, *args, **kwargs)
        return wrapper
    return decorate


def error(message, status=400):
    return JsonResponse({'ok': False, 'error': message}, status=status)


def int_or_404(value):
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise Http404()
    if not 0 <= number < 2 ** 31:
        raise Http404()
    return number


def int_param(request, name, default, lowest, highest):
    try:
        return min(max(int(request.GET.get(name, default)), lowest), highest)
    except (TypeError, ValueError):
        return default


def owner_by_name(username):
    if not isinstance(username, str):
        raise Http404()
    return get_object_or_404(Profile.objects.select_related('user'), user__username=username)


def get_file(file_id, **filters):
    return get_object_or_404(WorkspaceFile.objects.select_related('owner__user'), id=int_or_404(file_id), **filters)


def log(request, file, flag, message=''):
    LogEntry.objects.log_action(
        user_id=request.user.id, content_type_id=ContentType.objects.get_for_model(WorkspaceFile).id,
        object_id=file.id, object_repr='%s: %s' % (file.owner.user.username, file.name), action_flag=flag,
        change_message=message)


class Trees:
    """Every file of some users, read once: paths, folder sizes and what a folder holds."""

    def __init__(self, owner_ids):
        rows = WorkspaceFile.objects.filter(owner_id__in=set(owner_ids)).annotate(size=OctetLength('content'))
        self.nodes = {row['id']: row for row in
                      rows.values('id', 'parent_id', 'owner_id', 'name', 'is_folder', 'size')}
        self.children = defaultdict(list)
        for node in self.nodes.values():
            self.children[node['parent_id']].append(node['id'])

    def chain(self, file_id):
        """The node and the folders above it, top first; a looped chain stops where it repeats."""
        out, seen = [], set()
        while file_id in self.nodes and file_id not in seen:
            seen.add(file_id)
            out.append(self.nodes[file_id])
            file_id = self.nodes[file_id]['parent_id']
        return out[::-1]

    def path(self, file_id):
        return '/'.join(node['name'] for node in self.chain(file_id))

    def subtree(self, file_id):
        found, queue = [], [file_id]
        seen = set()
        while queue:
            current = queue.pop()
            if current in seen or current not in self.nodes:
                continue
            seen.add(current)
            found.append(current)
            queue.extend(self.children.get(current, ()))
        return found

    def total(self, file_id):
        return sum(self.nodes[i]['size'] for i in self.subtree(file_id) if not self.nodes[i]['is_folder'])


def item_dict(file, trees):
    return {
        'id': file.id,
        'name': file.name,
        'path': trees.path(file.id),
        'folder': file.is_folder,
        'parent': file.parent_id,
        'language': file.language,
        'owner': file.owner.user.username,
        'size': trees.total(file.id) if file.is_folder else trees.nodes[file.id]['size'],
        'inside': len(trees.subtree(file.id)) - 1 if file.is_folder else 0,
        'modified': file.modified.isoformat(),
        'shared': bool(file.share_key),
    }


def item_response(file):
    return JsonResponse({'ok': True, 'item': item_dict(file, Trees([file.owner_id]))})


@require_GET
@explorer_view('view')
def user_files(request):
    owners = (Profile.objects.filter(workspace_files__isnull=False).distinct()
              .values_list('user__username', flat=True).order_by('user__username')[:USERS_IN_FILTER])
    types = (WorkspaceFile.objects.filter(is_folder=False).exclude(language='')
             .values_list('language', flat=True).distinct().order_by('language'))
    perms = {name: request.user.has_perm('judge.%s_workspacefile' % name) for name in ('add', 'change', 'delete')}
    return render(request, 'admin/user_files.html', {
        'title': _('Файлы пользователей'),
        'owners': owners,
        'types': types,
        'chosen_user': request.GET.get('user', ''),
        'config': {'perms': perms, 'strings': ui_strings()},
    })


def filtered_files(request):
    """What the list shows and the folders leading to it.

    A chosen user (or folder) is browsed level by level; a search or a type filter looks through
    everything of the chosen user, or of all users.
    """
    files = WorkspaceFile.objects.all()
    query = request.GET.get('q', '').replace('\x00', '').strip()
    kind = request.GET.get('type', '').replace('\x00', '')
    username = request.GET.get('user', '').replace('\x00', '')
    folder = None
    if request.GET.get('folder'):
        folder = get_file(request.GET['folder'], is_folder=True)
    elif username:
        files = files.filter(owner=owner_by_name(username))

    if query or kind:
        if folder:
            files = files.filter(owner_id=folder.owner_id)
        if query:
            files = files.filter(name__icontains=query)
        if kind == 'folder':
            files = files.filter(is_folder=True)
        elif kind == 'none':
            files = files.filter(is_folder=False, language='')
        elif kind:
            files = files.filter(is_folder=False, language=kind)
        return files, False, folder
    if folder:
        return files.filter(parent=folder), True, folder
    if username:
        return files.filter(parent=None), True, None
    return files, False, None


@require_GET
@explorer_view('view')
def file_list(request):
    files, browsing, folder = filtered_files(request)
    key = SORT_FIELDS.get(request.GET.get('sort'), SORT_FIELDS['modified'])
    ascending = request.GET.get('dir') == 'asc'
    order = key.asc() if ascending else key.desc()
    # Folders stay on top while browsing, as in any file manager.
    ordering = (['-is_folder'] if browsing else []) + [order, 'id' if ascending else '-id']

    limit = int_param(request, 'limit', PAGE_SIZE, 1, PAGE_SIZE * 4)
    offset = int_param(request, 'offset', 0, 0, 10 ** 7)
    page = list(files.select_related('owner__user').defer('content', 'stdin').order_by(*ordering)
                [offset:offset + limit + 1])
    more, page = len(page) > limit, page[:limit]
    trees = Trees([file.owner_id for file in page] + ([folder.owner_id] if folder else []))
    data = {'ok': True, 'items': [item_dict(file, trees) for file in page], 'more': more}
    if offset == 0:
        data['total'] = files.count()
        data['crumbs'] = [{'id': node['id'], 'name': node['name']} for node in trees.chain(folder.id)] if folder else []
        data['owner'] = folder.owner.user.username if folder else request.GET.get('user', '')
        data['stats'] = totals()
    return JsonResponse(data)


def totals():
    result = WorkspaceFile.objects.aggregate(
        users=Count('owner', distinct=True), files=Count('id', filter=Q(is_folder=False)),
        folders=Count('id', filter=Q(is_folder=True)), size=Sum(OctetLength('content')))
    result['size'] = result['size'] or 0
    return result


@require_GET
@explorer_view('view')
def file_item(request, file_id):
    file = get_file(file_id)
    activity.log_view(request, 'WorkspaceFile', file.id, '%s: %s' % (file.owner.user.username, file.name))
    binary = file.language in FILE_LANGUAGES
    content = '' if file.is_folder or binary else file.content
    return JsonResponse({
        'ok': True,
        'item': item_dict(file, Trees([file.owner_id])),
        'content': content[:PREVIEW_LIMIT],
        'truncated': len(content) > PREVIEW_LIMIT,
        'binary': binary,
        'stdin': file.stdin[:PREVIEW_LIMIT],
        'share_key': file.share_key,
    })


@require_GET
@explorer_view('view')
def folder_list(request):
    """The folders of one user, for the «move to» choice."""
    username = request.GET.get('user')
    if not username:
        return JsonResponse({'ok': True, 'folders': []})
    owner = owner_by_name(username)
    trees = Trees([owner.id])
    folders = [{'id': node['id'], 'path': trees.path(node['id'])} for node in trees.nodes.values() if node['is_folder']]
    return JsonResponse({'ok': True, 'folders': sorted(folders, key=lambda f: f['path'].lower())})


@require_POST
@explorer_view('add')
def file_create(request):
    data = read_json(request)
    if not data.get('user'):
        return error(_('Выберите пользователя.'))
    owner = owner_by_name(data['user'])
    name = clean_name(data.get('name'))
    if name is None:
        return error(_('Недопустимое имя.'))
    parent = get_file(data['parent'], owner=owner, is_folder=True) if data.get('parent') else None
    if parent is not None and parent.depth() + 1 >= MAX_DEPTH:
        return error(_('Слишком глубокая вложенность папок.'))
    if WorkspaceFile.objects.filter(owner=owner).count() >= MAX_FILES_PER_USER:
        return error(_('У пользователя слишком много файлов.'))
    is_folder = bool(data.get('folder'))
    language, content = '', ''
    if not is_folder:
        language = language_for_name(name, available_languages())
        content = data.get('content') if isinstance(data.get('content'), str) else ''
        if len(content.encode()) > size_limit(language):
            return error(_('Файл слишком большой.'))
    try:
        with transaction.atomic():
            file = WorkspaceFile.objects.create(owner=owner, parent=parent, name=name, is_folder=is_folder,
                                                language=language, content=content)
            log(request, file, ADDITION)
    except IntegrityError:
        return error(_('Здесь уже есть файл с таким именем.'))
    return item_response(file)


@require_POST
@explorer_view('change')
def file_save(request, file_id):
    file = get_file(file_id, is_folder=False)
    content = read_json(request).get('content')
    if not isinstance(content, str) or file.language in FILE_LANGUAGES:
        return error(_('Этот файл нельзя изменить здесь.'))
    if len(content.encode()) > size_limit(file.language):
        return error(_('Файл слишком большой.'))
    with transaction.atomic():
        file.content = content
        file.save(update_fields=['content', 'modified'])
        log(request, file, CHANGE, 'content')
    return item_response(file)


@require_POST
@explorer_view('change')
def file_rename(request, file_id):
    file = get_file(file_id)
    name = clean_name(read_json(request).get('name'))
    if name is None:
        return error(_('Недопустимое имя.'))
    old, file.name = file.name, name
    fields = ['name', 'modified']
    language = '' if file.is_folder else language_for_name(name, available_languages())
    if language:
        file.language = language
        fields.append('language')
    try:
        with transaction.atomic():
            file.save(update_fields=fields)
            log(request, file, CHANGE, 'renamed from %s' % old)
    except IntegrityError:
        return error(_('Здесь уже есть файл с таким именем.'))
    return item_response(file)


@require_POST
@explorer_view('change')
def file_move(request, file_id):
    target = read_json(request).get('parent')
    try:
        with transaction.atomic():
            file = get_file(file_id)
            # The same lock as the user's own moves, so that two moves cannot close a loop.
            Profile.objects.select_for_update().get(id=file.owner_id)
            file.refresh_from_db(fields=['parent'])
            parent = get_file(target, owner_id=file.owner_id, is_folder=True) if target else None
            if parent is not None:
                if file.is_folder and parent.is_inside(file):
                    return error(_('Папку нельзя переместить внутрь неё самой.'))
                if parent.depth() + 1 >= MAX_DEPTH:
                    return error(_('Слишком глубокая вложенность папок.'))
            file.parent = parent
            file.save(update_fields=['parent', 'modified'])
            log(request, file, CHANGE, 'moved to %s' % (parent.name if parent else '/'))
    except IntegrityError:
        return error(_('Здесь уже есть файл с таким именем.'))
    return item_response(file)


def selected_files(ids):
    """The chosen files and the trees of their owners; folders bring everything inside."""
    chosen = list(WorkspaceFile.objects.filter(id__in=ids).select_related('owner__user').defer('content', 'stdin'))
    trees = Trees([file.owner_id for file in chosen])
    every = {i for file in chosen for i in trees.subtree(file.id)}
    return chosen, trees, every


def parse_ids(values):
    if not isinstance(values, list) or not 0 < len(values) <= MAX_SELECTION:
        return None
    if not all(type(v) is int and 0 < v < 2 ** 31 for v in values):
        return None
    return values


@require_POST
@explorer_view('delete')
def file_delete(request):
    """Without `confirm: true` nothing is deleted: the answer says what would go."""
    data = read_json(request)
    ids = parse_ids(data.get('ids'))
    if ids is None:
        return error(_('Ничего не выбрано.'))
    chosen, trees, every = selected_files(ids)
    if data.get('confirm') is not True:
        folders = sum(1 for i in every if trees.nodes[i]['is_folder'])
        names = sorted('%s/%s' % (file.owner.user.username, trees.path(file.id)) for file in chosen)
        return JsonResponse({'ok': True, 'files': len(every) - folders, 'folders': folders,
                             'users': len({file.owner_id for file in chosen}),
                             'names': names[:NAMES_IN_CONFIRMATION]})
    with transaction.atomic():
        for file in chosen:
            log(request, file, DELETION, trees.path(file.id))
        WorkspaceFile.objects.filter(id__in=every).delete()
    return JsonResponse({'ok': True, 'deleted': len(every)})


def safe_part(name):
    """One step of a path inside an archive: never a separator or a way up."""
    name = name.replace('/', '_').replace('\\', '_')
    return '_' if name in ('', '.', '..') else name


def attachment(content, content_type, filename):
    response = HttpResponse(content, content_type=content_type)
    ascii_name = re.sub(r'[^A-Za-z0-9_.-]+', '_', filename).strip('_.') or 'file'
    response['Content-Disposition'] = 'attachment; filename="%s"' % ascii_name
    response['X-Content-Type-Options'] = 'nosniff'
    return response


def zip_of(ids, trees):
    files = WorkspaceFile.objects.filter(id__in=ids).select_related('owner__user').order_by('owner_id', 'id')
    out, used = io.BytesIO(), set()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as archive:
        for file in files.iterator(chunk_size=200):
            parts = [file.owner.user.username] + [node['name'] for node in trees.chain(file.id)]
            path = '/'.join(safe_part(part) for part in parts)
            if path in used:
                path = '%s~%d' % (path, file.id)
            used.add(path)
            if file.is_folder:
                archive.writestr(path + '/', '')
            else:
                archive.writestr(path, file_bytes(file))
    return out.getvalue()


@require_GET
@explorer_view('view')
def file_download(request):
    """One file as it is; several files, folders or a whole user as a zip archive."""
    username = request.GET.get('user')
    activity.log_view(request, 'WorkspaceFile', request.GET.get('ids', '')[:40], 'download %s' % (username or ''))
    if request.GET.get('ids'):
        ids = parse_ids([int_or_404(value) for value in request.GET['ids'].split(',')[:MAX_SELECTION + 1]])
        if ids is None:
            raise Http404()
        chosen, trees, every = selected_files(ids)
        if not chosen:
            raise Http404()
        if len(chosen) == 1 and not chosen[0].is_folder:
            return attachment(file_bytes(chosen[0]), 'application/octet-stream', chosen[0].name)
        name = chosen[0].owner.user.username if len(chosen) == 1 else 'files'
    else:
        if not username:
            raise Http404()
        owner = owner_by_name(username)
        trees = Trees([owner.id])
        every, name = set(trees.nodes), username
    return attachment(zip_of(every, trees), 'application/zip', '%s.zip' % name)


def ui_strings():
    return {
        'empty': _('Ничего не найдено'),
        'loading': _('Загрузка…'),
        'all': _('Все файлы'),
        'files': _('файлов'),
        'folders': _('папок'),
        'users': _('пользователей'),
        'folder': _('Папка'),
        'found': _('Найдено'),
        'selected': _('Выбрано'),
        'download': _('Скачать'),
        'rename': _('Переименовать'),
        'move': _('Переместить'),
        'delete': _('Удалить'),
        'save': _('Сохранить'),
        'saved': _('Сохранено'),
        'cancel': _('Отмена'),
        'edit': _('Изменить'),
        'name': _('Имя'),
        'newFile': _('Новый файл'),
        'newFolder': _('Новая папка'),
        'moveTo': _('Куда переместить'),
        'top': _('В корень'),
        'deleteTitle': _('Удалить без возможности восстановления?'),
        'binary': _('Файл проекта: скачайте, чтобы открыть.'),
        'truncated': _('Показано только начало.'),
        'input': _('Ввод'),
        'inside': _('Элементов внутри'),
        'share': _('Публичная ссылка'),
        'chooseUser': _('Выберите пользователя.'),
        'failed': _('Не получилось. Обновите страницу.'),
        'unsaved': _('Изменения не сохранены. Закрыть?'),
    }
