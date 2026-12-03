import io
import re
import zipfile

from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Func, IntegerField, Max, Q, Sum
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils.translation import gettext as _

from judge.models import Profile, WorkspaceFile
from judge.utils.languages import FILE_LANGUAGES
from judge.views.workspace import file_bytes

USERS_PER_PAGE = 50
PREVIEW_LIMIT = 200_000


class OctetLength(Func):
    """Size in bytes, the same figure the file page shows."""
    function = 'OCTET_LENGTH'
    output_field = IntegerField()


def human_size(n):
    n = n or 0
    if n < 1024:
        return '%d B' % n
    if n < 1024 * 1024:
        return '%.1f KB' % (n / 1024)
    return '%.1f MB' % (n / 1024 / 1024)


def build_tree(files):
    """Nested folders first, then files, by name. Returns the root list; every node gets `kids` and `total`."""
    nodes = {f.id: f for f in files}
    for f in files:
        f.kids = []
        f.total = 0 if f.is_folder else len((f.content or '').encode())
    roots = []
    for f in files:
        parent = nodes.get(f.parent_id)
        (parent.kids if parent else roots).append(f)

    def finish(node):
        node.kids.sort(key=lambda k: (not k.is_folder, k.name.lower()))
        for kid in node.kids:
            finish(kid)
            node.total += kid.total
        node.count = sum(1 if not kid.is_folder else kid.count for kid in node.kids)

    roots.sort(key=lambda k: (not k.is_folder, k.name.lower()))
    for r in roots:
        finish(r)
    return roots


def flatten(nodes, selected_id, open_ids, depth=0):
    rows = []
    for node in nodes:
        rows.append({'node': node, 'depth': depth, 'parent': node.parent_id or 0, 'size': human_size(node.total),
                     'selected': node.id == selected_id, 'open': node.id in open_ids})
        if node.is_folder:
            rows.extend(flatten(node.kids, selected_id, open_ids, depth + 1))
    return rows


def path_of(file):
    return '/'.join(reversed([file.name] + [n.name for n in file.ancestors()]))


def zip_response(owner, files):
    by_parent = {}
    for f in files:
        by_parent.setdefault(f.parent_id, []).append(f)
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as zf:
        def walk(parent_id, path):
            for f in by_parent.get(parent_id, []):
                if f.is_folder:
                    zf.writestr(path + f.name + '/', '')
                    walk(f.id, path + f.name + '/')
                else:
                    zf.writestr(path + f.name, file_bytes(f))
        walk(None, '')
    response = HttpResponse(out.getvalue(), content_type='application/zip')
    name = re.sub(r'[^A-Za-z0-9_.-]+', '_', owner.user.username).strip('_') or 'user'
    response['Content-Disposition'] = 'attachment; filename="%s-files.zip"' % name
    return response


@staff_member_required
def user_files(request):
    if not request.user.is_superuser:
        raise PermissionDenied()

    username = request.GET.get('user')
    if username:
        return one_user(request, username)

    query = request.GET.get('q', '').strip()
    try:
        limit = max(USERS_PER_PAGE, int(request.GET.get('limit', USERS_PER_PAGE)))
    except ValueError:
        limit = USERS_PER_PAGE
    owners = (Profile.objects.filter(workspace_files__isnull=False)
              .annotate(files=Count('workspace_files', filter=Q(workspace_files__is_folder=False)),
                        folders=Count('workspace_files', filter=Q(workspace_files__is_folder=True)),
                        size=Sum(OctetLength('workspace_files__content')),
                        last=Max('workspace_files__modified'))
              .select_related('user').order_by('-last'))
    if query:
        owners = owners.filter(user__username__icontains=query)
    total_users = owners.count()
    rows = list(owners[:limit])
    for owner in rows:
        owner.human = human_size(owner.size)
    totals = WorkspaceFile.objects.aggregate(files=Count('id', filter=Q(is_folder=False)),
                                             folders=Count('id', filter=Q(is_folder=True)),
                                             size=Sum(OctetLength('content')))
    return render(request, 'admin/user_files.html', {
        'title': _('Файлы пользователей в компиляторе'),
        'rows': rows, 'query': query, 'total_users': total_users, 'totals': totals,
        'total_size': human_size(totals['size']),
        'more': limit + USERS_PER_PAGE if total_users > limit else None,
    })


def one_user(request, username):
    owner = get_object_or_404(Profile.objects.select_related('user'), user__username=username)
    files = list(WorkspaceFile.objects.filter(owner=owner).select_related('parent'))
    if request.GET.get('download') == 'zip':
        return zip_response(owner, files)

    selected = None
    if request.GET.get('file'):
        try:
            selected = next(f for f in files if f.id == int(request.GET['file']))
        except (StopIteration, ValueError):
            raise Http404()
        if request.GET.get('download') == 'file' and not selected.is_folder:
            response = HttpResponse(file_bytes(selected), content_type='application/octet-stream')
            safe = re.sub(r'[^A-Za-z0-9_.-]+', '_', selected.name).strip('_') or 'file'
            response['Content-Disposition'] = 'attachment; filename="%s"' % safe
            return response

    open_ids = set()
    if selected:
        open_ids = {n.pk for n in selected.ancestors()}
        if selected.is_folder:
            open_ids.add(selected.pk)

    ordered = {f.id: f for f in files}
    tree = build_tree(list(ordered.values()))
    rows = flatten(tree, selected.id if selected else None, open_ids)
    # Top-level folders ("projects") start open when the person has not chosen anything yet.
    if not selected:
        for row in rows:
            if row['depth'] == 0:
                row['open'] = True

    content, binary, truncated = '', False, False
    if selected and not selected.is_folder:
        if selected.language in FILE_LANGUAGES:
            binary = True
        else:
            content = selected.content
            if len(content) > PREVIEW_LIMIT:
                content, truncated = content[:PREVIEW_LIMIT], True

    return render(request, 'admin/user_files_one.html', {
        'title': _('Файлы %s') % username,
        'owner': owner, 'rows': rows, 'selected': selected,
        'selected_path': path_of(selected) if selected else '',
        'selected_size': human_size(len((selected.content or '').encode())) if selected and not selected.is_folder
        else '',
        'content': content, 'binary': binary, 'truncated': truncated,
        'n_files': sum(1 for f in files if not f.is_folder),
        'n_folders': sum(1 for f in files if f.is_folder),
        'size': human_size(sum(len((f.content or '').encode()) for f in files if not f.is_folder)),
    })
