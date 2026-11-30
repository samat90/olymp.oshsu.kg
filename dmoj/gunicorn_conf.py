"""gunicorn settings for olymp.oshsu.kg.

    gunicorn -c dmoj/gunicorn_conf.py -b 127.0.0.1:8000 dmoj.wsgi:application

A page costs ~35 ms of CPU, but a worker is also busy while the database answers. With only one worker per
core plus one (3 on the 2-core server) three slow pages stopped everything else, the answers of a quiz too.
So there are two workers per core and two spare; at most 12 to keep the memory of a bigger machine in hand.
"""
import multiprocessing
import os

workers = int(os.environ.get('OLYMP_WEB_WORKERS', min(multiprocessing.cpu_count() * 2 + 2, 12)))
timeout = 60
graceful_timeout = 30
# A queue of waiting connections during the login rush at the start of an olympiad.
backlog = 2048
# Restart workers now and then so memory does not creep up during a long day. A quiz with 1000 phones
# makes ~500 requests a second, so a small limit would restart every worker each few seconds
# (a restart loads the whole site again and the requests queued behind it wait).
max_requests = 50000
max_requests_jitter = 5000
accesslog = os.environ.get('OLYMP_ACCESS_LOG', '/var/log/olymp/gunicorn-access.log')
errorlog = os.environ.get('OLYMP_ERROR_LOG', '/var/log/olymp/gunicorn-error.log')
