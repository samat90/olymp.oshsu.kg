"""URLs of «Проекты», included at /projects/ by dmoj/urls.py."""
from django.urls import path

from judge.views.hosting import admin, agent, github, student, teacher

urlpatterns = [
    # A learner's projects (student.py)
    path('', student.index, name='hosting_index'),
    path('new/', student.create, name='hosting_new'),
    path('repos', student.repos, name='hosting_repos'),
    path('branches', student.branches, name='hosting_branches'),
    path('detect', student.detect, name='hosting_detect'),
    path('check-name', student.check_name, name='hosting_check_name'),
    path('<int:pk>/', student.view, name='hosting_view'),
    path('<int:pk>/state', student.state, name='hosting_state'),
    path('<int:pk>/logs', student.logs, name='hosting_logs'),
    path('<int:pk>/action', student.action, name='hosting_action'),
    path('<int:pk>/env', student.env, name='hosting_env'),
    path('<int:pk>/settings', student.settings, name='hosting_settings'),
    path('<int:pk>/stats', student.stats, name='hosting_stats'),
    path('<int:pk>/builds', student.builds, name='hosting_builds'),

    # GitHub (github.py)
    path('github/connect', github.connect, name='hosting_github_connect'),
    path('github/callback', github.callback, name='hosting_github_callback'),
    path('github/disconnect', github.disconnect, name='hosting_github_disconnect'),
    path('github/webhook', github.webhook, name='hosting_github_webhook'),

    # The agent on the VM (agent.py, judge.utils.hosting.protocol)
    path('agent/pair', agent.pair, name='hosting_agent_pair'),
    path('agent/sync', agent.sync, name='hosting_agent_sync'),
    path('agent/vm-report', agent.vm_report, name='hosting_agent_vm_report'),

    # The owner of the platform (admin.py)
    path('admin/', admin.dashboard, name='hosting_admin'),
    path('admin/metrics', admin.metrics, name='hosting_admin_metrics'),
    path('admin/projects', admin.projects, name='hosting_admin_projects'),
    path('admin/users', admin.users, name='hosting_admin_users'),
    path('admin/queue', admin.queue, name='hosting_admin_queue'),
    path('admin/settings', admin.settings, name='hosting_admin_settings'),
    path('admin/agent', admin.agent, name='hosting_admin_agent'),
    path('admin/action', admin.action, name='hosting_admin_action'),
    path('admin/user-action', admin.user_action, name='hosting_admin_user_action'),

    # Teachers: projects handed in to their courses (teacher.py)
    path('teacher/', teacher.index, name='hosting_teacher'),
]
