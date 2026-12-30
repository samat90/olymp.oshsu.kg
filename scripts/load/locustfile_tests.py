"""Load test of «Тесты»: many students write one test at the same time.

    python manage.py shell < scripts/load/seed_tests.py
    TEST_CODE=$(cat /tmp/load-test.code) locust -f scripts/load/locustfile_tests.py --host http://127.0.0.1:8080 \\
        -u 300 -r 10 --headless -t 10m

Every virtual student enters as a guest, opens the test, answers the questions one by one after a human-like pause
(each answer is saved at once, as on the real page), polls the state like the page does, and hands the work in.
Run it on the laptop copy or with the owner on the server, never alone against the live site.
"""
import json
import os
import random
import re
import time

from locust import HttpUser, between, task

CODE = os.environ.get('TEST_CODE', '')
PAUSE = float(os.environ.get('TEST_PAUSE', '8'))       # seconds a student thinks over a question, on average
CSRF_RE = re.compile(r"""name=["']csrfmiddlewaretoken["'] value=["']([^"']+)""")
CONFIG_RE = re.compile(r'window\.EXAM = (\{.*?\});\n', re.S)
counter = iter(range(1, 1000000))


def answer_for(question):
    t = question['type']
    options = [o['id'] for o in question.get('options', [])]
    if t in ('single', 'truefalse', 'poll') or (t == 'code' and options):
        return random.choice(options)
    if t == 'multi':
        return random.sample(options, random.randint(1, len(options)))
    if t == 'order':
        random.shuffle(options)
        return options
    if t == 'number':
        return str(random.randint(1, 100))
    return random.choice(['42', 'Бишкек', 'python', 'цикл', 'массив'])


class Student(HttpUser):
    wait_time = between(1, 2)

    def on_start(self):
        self.done = False
        self.questions = []
        self.next = 0
        self.answer_at = 0
        self.poll_at = 0
        name = 'Студент %d_%d' % (os.getpid() % 1000, next(counter))
        page = self.client.get('/t/%s/' % CODE, name='start page')
        token = CSRF_RE.search(page.text)
        self.csrf = self.client.cookies.get('csrftoken', '') or (token.group(1) if token else '')
        self.client.post('/t/%s/go/' % CODE, {'name': name, 'group': 'НАГР-1', 'csrfmiddlewaretoken': self.csrf},
                         headers={'Referer': self.host + '/t/%s/' % CODE}, name='go', allow_redirects=False)
        take = self.client.get('/t/%s/take/' % CODE, name='take page')
        found = CONFIG_RE.search(take.text)
        if not found:
            self.done = True
            return
        config = json.loads(found.group(1))
        self.questions = config.get('questions', [])
        self.csrf = self.client.cookies.get('csrftoken', self.csrf)
        self.answer_at = time.time() + random.uniform(.5, 1.5) * PAUSE

    def post(self, url, body, name):
        return self.client.post(url, json.dumps(body), name=name, headers={
            'Content-Type': 'application/json', 'X-CSRFToken': self.csrf, 'X-Requested-With': 'fetch',
            'Referer': self.host + '/t/%s/take/' % CODE})

    @task
    def write(self):
        if self.done:
            return
        now = time.time()
        if now >= self.poll_at:
            self.client.get('/t/%s/state/' % CODE, name='state')
            self.poll_at = now + 30
        if now < self.answer_at:
            return
        if self.next < len(self.questions):
            question = self.questions[self.next]
            self.post('/t/%s/answer/' % CODE, {'index': question['i'], 'value': answer_for(question),
                                               'time_ms': int(PAUSE * 1000)}, 'answer')
            if random.random() < .05:
                self.post('/t/%s/event/' % CODE, {'kind': 'blur'}, 'event')
            self.next += 1
            self.answer_at = now + random.uniform(.5, 1.5) * PAUSE
            return
        self.post('/t/%s/submit/' % CODE, {}, 'submit')
        self.done = True
