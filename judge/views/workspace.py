"""Online editor: run tokens and the Compiler section (files, folders, terminal)."""
import base64
import io
import json
import re
import zipfile

from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import ObjectDoesNotExist
from django.db import IntegrityError, transaction
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_POST

from judge.models import Problem, Profile, WorkspaceFile
from judge.models.workspace import MAX_DEPTH, MAX_FILE_SIZE, MAX_FILES_PER_USER
from judge.utils.languages import FILE_LANGUAGES, MAX_PROJECT, problem_languages
from judge.utils.runner import make_token, public_url, runner_enabled
from judge.utils.views import generic_message

NAME_RE = re.compile(r'^[^\\/:*?"<>|\x00-\x1f]{1,100}$')
# When two languages share an extension, the first one listed wins.
PREFERRED = ['CPP17', 'CPP20', 'C', 'PY3', 'JAVA8', 'JAVA', 'CSHARP', 'MONOCS', 'NODEJS', 'GO', 'KOTLIN', 'PAS']


GUEST_TOKENS_PER_10_MIN = 300


def in_live_contest(request):
    participation = getattr(request, 'participation', None)
    return bool(participation is not None and participation.live and not participation.ended)


def available_languages():
    languages = problem_languages()
    online = list(languages.filter(judges__online=True).distinct().order_by('name'))
    if online:
        return online
    # Judges restarting: still show the languages they normally have.
    return list(languages.filter(judges__isnull=False).distinct().order_by('name'))


def editor_language_info(languages):
    """What the editor needs to know about each language."""
    return [{
        'id': lang.id,
        'key': lang.key,
        'name': lang.name,
        'ace': lang.ace,
        'ext': lang.extension,
        'template': lang.template,
        'file': lang.key in FILE_LANGUAGES,
    } for lang in languages]


def language_for_name(name, languages):
    ext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
    matches = [lang for lang in languages if lang.extension.lower() == ext]
    if not matches:
        return ''
    matches.sort(key=lambda lang: PREFERRED.index(lang.key) if lang.key in PREFERRED else len(PREFERRED))
    return matches[0].key


def size_limit(language):
    return MAX_PROJECT if language in FILE_LANGUAGES else MAX_FILE_SIZE


def file_bytes(file):
    """What the user downloads: project files (.sb3) are kept base64-encoded."""
    if file.language in FILE_LANGUAGES:
        try:
            return base64.b64decode(file.content, validate=True)
        except ValueError:
            pass
    return file.content.encode('utf-8')


def json_error(message, status=400):
    return JsonResponse({'ok': False, 'error': message}, status=status)


def read_json(request):
    try:
        data = json.loads(request.body or b'{}')
    except ValueError:
        return {}
    # Only an object is a request, and PostgreSQL cannot store the NUL character.
    if not isinstance(data, dict) or any(isinstance(v, str) and '\x00' in v for v in data.values()):
        return {}
    return data


def runner_user(request):
    """Who the runner limits: the user, or for a guest the browser session."""
    if request.user.is_authenticated:
        return request.user.id
    if not request.session.session_key:
        request.session.save()
    return 'guest-' + request.session.session_key


@require_POST
def runner_token(request):
    if not runner_enabled():
        return json_error(_('Code runner is not configured.'), 503)
    if not request.user.is_authenticated:
        # Guests may run code in the Compiler; a flood of new sessions from one address is cut off.
        ip = request.META.get('HTTP_X_REAL_IP') or request.META.get('REMOTE_ADDR') or '?'
        key = 'runner-guest-tokens:' + ip
        cache.add(key, 0, 600)
        if cache.incr(key) > GUEST_TOKENS_PER_10_MIN:
            return json_error(_('Too many runs. Wait a few minutes or sign in.'), 429)
        if request.body and read_json(request).get('problem'):
            return json_error(_('Sign in to run code for problems.'), 403)

    data = read_json(request)
    code = data.get('problem')
    live = in_live_contest(request)

    if code:
        try:
            problem = Problem.objects.get(code=code)
        except Problem.DoesNotExist:
            return json_error(_('Problem not found.'), 404)
        if not problem.is_accessible_by(request.user):
            return json_error(_('Problem not found.'), 404)
        if live and not problem.contests.filter(contest_id=request.participation.contest_id).exists():
            return json_error(_('During the contest you can only run code for contest problems.'), 403)
        languages = list(problem.allowed_languages.values_list('key', flat=True))
        time_limit = problem.time_limit
        memory_limit = problem.memory_limit
    else:
        # The Compiler section stays open during a contest.
        languages = [lang.key for lang in available_languages()]
        time_limit = None
        memory_limit = None

    token, expires = make_token(runner_user(request), languages, time_limit, memory_limit)
    return JsonResponse({'ok': True, 'token': token, 'expires': expires, 'url': public_url()})


def workspace(request):
    # Open to guests: they can write and run code; keeping files needs an account.
    languages = available_languages()
    return render(request, 'workspace/index.html', {
        'title': _('Compiler'),
        'guest': not request.user.is_authenticated,
        'in_contest': in_live_contest(request),
        'languages': editor_language_info(languages),
        'runner_enabled': runner_enabled(),
        'limits': {'files': MAX_FILES_PER_USER, 'size': MAX_FILE_SIZE},
    })


def shared_file(request, key):
    if in_live_contest(request):
        return generic_message(request, _('Sharing is turned off during the contest'),
                               _('Shared code cannot be opened while you are taking part in a contest.'))
    file = get_object_or_404(WorkspaceFile.objects.select_related('owner__user'), share_key=key, is_folder=False)
    languages = available_languages()
    return render(request, 'workspace/shared.html', {
        'title': file.name,
        'file': file,
        'file_data': file.as_dict(with_content=True),
        'languages': editor_language_info(languages),
    })


def workspace_api(view, closed_in_contest=False):
    """Login and JSON. Sharing code is closed while the user takes part in a contest,
    so that solutions cannot be passed around through links."""
    @login_required
    def wrapper(request, *args, **kwargs):
        if closed_in_contest and in_live_contest(request):
            return json_error(_('Sharing is turned off during the contest.'), 403)
        return view(request, *args, **kwargs)
    wrapper.__name__ = view.__name__
    return wrapper


def no_sharing_in_contest(view):
    return workspace_api(view, closed_in_contest=True)


def get_own(request, file_id, folder=None):
    qs = WorkspaceFile.objects.filter(owner=request.profile)
    if folder is not None:
        qs = qs.filter(is_folder=folder)
    try:
        return qs.get(id=file_id)
    except (WorkspaceFile.DoesNotExist, ValueError, TypeError):
        raise Http404()


def clean_name(name):
    name = name.strip() if isinstance(name, str) else ''
    if not NAME_RE.match(name) or name in ('.', '..'):
        return None
    return name


@workspace_api
@require_GET
def api_list(request):
    files = WorkspaceFile.objects.filter(owner=request.profile).defer('content', 'stdin')
    return JsonResponse({'ok': True, 'files': [f.as_dict() for f in files]})


@workspace_api
@require_GET
def api_get(request, file_id):
    return JsonResponse({'ok': True, 'file': get_own(request, file_id).as_dict(with_content=True)})


@workspace_api
@require_POST
def api_create(request):
    data = read_json(request)
    name = clean_name(data.get('name'))
    if name is None:
        return json_error(_('Invalid name.'))
    parent = None
    if data.get('parent'):
        parent = get_own(request, data['parent'], folder=True)
        if parent.depth() + 1 >= MAX_DEPTH:
            return json_error(_('Folders are nested too deep.'))
    if WorkspaceFile.objects.filter(owner=request.profile).count() >= MAX_FILES_PER_USER:
        return json_error(_('You have too many files. Delete some first.'))

    is_folder = bool(data.get('folder'))
    language = ''
    content = ''
    if not is_folder:
        languages = available_languages()
        wanted = data.get('language')
        language = (wanted if isinstance(wanted, str) else '') or language_for_name(name, languages)
        if language not in {lang.key for lang in languages}:
            language = language_for_name(name, languages)
        template = next((lang.template for lang in languages if lang.key == language), '')
        content = data.get('content') if isinstance(data.get('content'), str) else template
        if len(content.encode()) > size_limit(language):
            return json_error(_('The file is larger than 64 KB.'))
        if data.get('import'):
            # Code written before signing in: an import repeated after a lost reply gives the same file.
            same = WorkspaceFile.objects.filter(owner=request.profile, parent=parent, is_folder=False,
                                                content=content).first()
            if same is not None:
                return JsonResponse({'ok': True, 'file': same.as_dict(with_content=True)})
    try:
        with transaction.atomic():
            file = WorkspaceFile.objects.create(owner=request.profile, parent=parent, name=name, is_folder=is_folder,
                                                language=language, content=content)
    except IntegrityError:
        return json_error(_('A file with this name already exists here.'))
    return JsonResponse({'ok': True, 'file': file.as_dict(with_content=True)})


@workspace_api
@require_POST
def api_save(request, file_id):
    file = get_own(request, file_id, folder=False)
    data = read_json(request)
    fields = []
    if isinstance(data.get('content'), str):
        # A larger limit only for a language the file may really have, not for whatever the request names.
        wanted = data.get('language')
        known = isinstance(wanted, str) and wanted in {lang.key for lang in available_languages()}
        if len(data['content'].encode()) > size_limit(wanted if known else file.language):
            return json_error(_('The file is larger than 64 KB.'))
        file.content = data['content']
        fields.append('content')
    if isinstance(data.get('stdin'), str):
        if len(data['stdin'].encode()) > MAX_FILE_SIZE:
            return json_error(_('The input is larger than 64 KB.'))
        file.stdin = data['stdin']
        fields.append('stdin')
    if isinstance(data.get('language'), str):
        if data['language'] in {lang.key for lang in available_languages()}:
            file.language = data['language']
            fields.append('language')
    if fields:
        file.save(update_fields=fields + ['modified'])
    return JsonResponse({'ok': True, 'file': file.as_dict()})


@workspace_api
@require_POST
def api_rename(request, file_id):
    file = get_own(request, file_id)
    name = clean_name(read_json(request).get('name'))
    if name is None:
        return json_error(_('Invalid name.'))
    file.name = name
    fields = ['name', 'modified']
    if not file.is_folder:
        new_language = language_for_name(name, available_languages())
        if new_language:
            file.language = new_language
            fields.append('language')
    try:
        with transaction.atomic():
            file.save(update_fields=fields)
    except IntegrityError:
        return json_error(_('A file with this name already exists here.'))
    return JsonResponse({'ok': True, 'file': file.as_dict()})


@workspace_api
@require_POST
def api_move(request, file_id):
    target = read_json(request).get('parent')
    try:
        with transaction.atomic():
            # One move of a user at a time: two crossing moves could otherwise put folders inside each other.
            Profile.objects.select_for_update().get(id=request.profile.id)
            file = get_own(request, file_id)
            parent = get_own(request, target, folder=True) if target else None
            if parent is not None:
                if file.is_folder and parent.is_inside(file):
                    return json_error(_('A folder cannot be moved into itself.'))
                if parent.depth() + 1 >= MAX_DEPTH:
                    return json_error(_('Folders are nested too deep.'))
            file.parent = parent
            file.save(update_fields=['parent', 'modified'])
    except IntegrityError:
        return json_error(_('A file with this name already exists here.'))
    return JsonResponse({'ok': True, 'file': file.as_dict()})


@workspace_api
@require_POST
def api_delete(request, file_id):
    get_own(request, file_id).delete()
    return JsonResponse({'ok': True})


@no_sharing_in_contest
@require_POST
def api_share(request, file_id):
    file = get_own(request, file_id, folder=False)
    if read_json(request).get('on', True):
        file.make_share_key()
    else:
        file.share_key = None
    file.save(update_fields=['share_key'])
    return JsonResponse({'ok': True, 'file': file.as_dict(with_content=True)})


@no_sharing_in_contest
@require_POST
def api_fork(request, key):
    try:
        source = WorkspaceFile.objects.get(share_key=key, is_folder=False)
    except ObjectDoesNotExist:
        raise Http404()
    if WorkspaceFile.objects.filter(owner=request.profile).count() >= MAX_FILES_PER_USER:
        return json_error(_('You have too many files. Delete some first.'))
    base, dot, ext = source.name.rpartition('.')
    if not dot:
        base, ext = source.name, ''
    for i in range(0, 100):
        name = source.name if i == 0 else '%s (%d)%s%s' % (base, i, dot, ext)
        try:
            with transaction.atomic():
                file = WorkspaceFile.objects.create(owner=request.profile, name=name[:100], language=source.language,
                                                    content=source.content, stdin=source.stdin)
            return JsonResponse({'ok': True, 'file': file.as_dict()})
        except IntegrityError:
            continue
    return json_error(_('A file with this name already exists here.'))


@workspace_api
@require_GET
def api_download(request):
    """A folder (or all files) as a zip archive."""
    files = list(WorkspaceFile.objects.filter(owner=request.profile))
    by_parent = {}
    for f in files:
        by_parent.setdefault(f.parent_id, []).append(f)
    root_id = request.GET.get('folder')
    if root_id:
        root = get_own(request, root_id, folder=True)
        start, prefix = root.id, root.name + '/'
        archive_name = root.name
    else:
        start, prefix = None, ''
        archive_name = 'olymp-files'

    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as zf:
        def walk(parent_id, path):
            for f in by_parent.get(parent_id, []):
                if f.is_folder:
                    zf.writestr(path + f.name + '/', '')
                    walk(f.id, path + f.name + '/')
                else:
                    zf.writestr(path + f.name, file_bytes(f))
        walk(start, prefix)
    response = HttpResponse(out.getvalue(), content_type='application/zip')
    safe = re.sub(r'[^A-Za-z0-9_.-]+', '_', archive_name).strip('_') or 'files'
    response['Content-Disposition'] = 'attachment; filename="%s.zip"' % safe
    return response
