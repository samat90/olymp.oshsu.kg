import os
import shutil
import unittest
from unittest import mock

import fakes
from olymphost import detect, templates
from test_detect import Repo, pkg


class TemplatesTest(unittest.TestCase):
    def setUp(self):
        self.templates = fakes.Settings().templates_dir
        self.work = fakes.tempdir('olymphost-gen-')
        self.support = os.path.join(self.work, 'olymphost')

    def tearDown(self):
        shutil.rmtree(self.work)

    def gen(self, stack, root, env=None, ca=''):
        g = templates.generate(stack, root, env or {}, self.templates, self.support, ca)
        text = fakes.read(g.dockerfile) if g.dockerfile else ''
        if g.support:
            for name in os.listdir(g.support):
                self.assertNotIn('{{', fakes.read(os.path.join(g.support, name)), name)
        self.assertNotIn('{{', text)
        return g, text

    def test_react(self):
        with Repo({'package.json': pkg({'vite': '5'}, {'build': 'vite build'}), 'package-lock.json': '{}'}) as root:
            g, text = self.gen('react', root, {'VITE_API': 'https://x', 'SECRET': 's'})
        self.assertIn('COPY package.json package-lock.json ./', text)
        self.assertIn('RUN npm ci', text)
        self.assertIn('ARG VITE_API', text)
        self.assertNotIn('SECRET', text)
        self.assertEqual(g.args, {'VITE_API': 'https://x'})
        self.assertIn('FROM nginx', text)
        self.assertIn('try_files $uri $uri/ /index.html', fakes.read(os.path.join(g.support, 'nginx.conf')))
        self.assertEqual(g.port, 8080)

    def test_static(self):
        with Repo({'public/index.html': ''}) as root:
            g, text = self.gen('static', root)
        self.assertIn('COPY public/ /usr/share/nginx/html/', text)
        self.assertIn('listen 8080', fakes.read(os.path.join(g.support, 'nginx.conf')))

    def test_django(self):
        manage = "os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'mysite.settings')"
        with Repo({'manage.py': manage, 'requirements.txt': 'django'}) as root:
            g, text = self.gen('django', root)
        self.assertIn('OLYMPHOST_SETTINGS=mysite.settings', text)
        self.assertIn('COPY requirements.txt ./', text)
        self.assertIn('whitenoise', text)
        start = fakes.read(os.path.join(g.support, 'start.sh'))
        self.assertIn('migrate --noinput', start)
        self.assertIn('collectstatic', start)
        self.assertTrue(os.access(os.path.join(g.support, 'start.sh'), os.X_OK))
        self.assertFalse(os.path.exists(os.path.join(g.support, 'Dockerfile')))

    def test_flask_and_fastapi(self):
        with Repo({'app.py': 'from flask import Flask\napp = Flask(__name__)', 'requirements.txt': 'flask'}) as root:
            g, text = self.gen('flask', root)
        self.assertIn("'app:app'", text)
        self.assertIn('gunicorn', text)
        with Repo({'main.py': 'from fastapi import FastAPI\napp = FastAPI()', 'pyproject.toml': ''}) as root:
            g, text = self.gen('fastapi', root)
        self.assertIn("uvicorn 'main:app'", text)
        self.assertIn('COPY . .\nRUN pip install .', text)

    def test_requirements_in_utf16(self):
        reqs = '\ufeffFlask==3.1.0\r\npsycopg2-binary\r\n'.encode('utf-16-le')
        with Repo({'app.py': 'from flask import Flask\napp = Flask(__name__)\n', 'requirements.txt': reqs}) as root:
            self.assertEqual(detect.db_drivers(root, 'flask'), ['postgres'])
            g, text = self.gen('flask', root)
        self.assertIn('COPY --from=olymphost requirements.txt /olymphost/requirements.txt', text)
        self.assertIn('RUN pip install -r /olymphost/requirements.txt', text)
        self.assertEqual(fakes.read(os.path.join(g.support, 'requirements.txt')), 'Flask==3.1.0\npsycopg2-binary\n')
        self.assertIn('UTF-16', g.info)

    def test_php(self):
        with Repo({'public/index.php': "new PDO('sqlite:../app.db');", 'composer.json': '{}'}) as root:
            g, text = self.gen('php', root)
        self.assertIn('COPY --from=olymphost link.sh sqlite.list dirs.list /olymphost/', text)
        self.assertEqual(fakes.read(os.path.join(g.support, 'sqlite.list')), 'app.db\n')
        self.assertEqual(fakes.read(os.path.join(g.support, 'dirs.list')), 'data\nstorage\nuploads\nupload\n')
        self.assertIn('composer install', text)
        self.assertIn('pdo_mysql', text)
        self.assertIn('root /var/www/html/public;', fakes.read(os.path.join(g.support, 'nginx.conf')))
        fpm = fakes.read(os.path.join(g.support, 'php-fpm.conf'))
        self.assertIn('listen = 127.0.0.1:9000', fpm)
        self.assertIn('clear_env = no', fpm)

    def test_docker(self):
        with Repo({'Dockerfile': 'FROM node\nEXPOSE 3000\n'}) as root:
            g = templates.generate('docker', root, {}, self.templates, self.support)
            self.assertEqual(g.dockerfile, os.path.join(root, 'Dockerfile'))
        self.assertIsNone(g.support)
        self.assertEqual(g.port, 3000)
        with Repo({}) as root:
            with self.assertRaises(detect.DetectError):
                templates.generate('docker', root, {}, self.templates, self.support)

    def test_pocketbase(self):
        with mock.patch.object(templates, 'pocketbase_version', return_value='0.30.1'):
            with Repo({'pb_migrations/1.js': ''}) as root:
                g, text = self.gen('pocketbase', root)
        self.assertIn('download/v0.30.1/pocketbase_0.30.1_linux_', text)
        self.assertIn('COPY pb_migrations /pb/pb_migrations', text)
        self.assertNotIn('COPY pb_hooks', text)
        self.assertIn('--dir=/data/pb_data', text)

    def test_pocketbase_version_lookup(self):
        class Answer:
            def __init__(self, data):
                self.data = data

            def read(self):
                return self.data

            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass
        templates._pocketbase.update(version='', at=0)
        with mock.patch('urllib.request.urlopen', return_value=Answer(b'{"tag_name": "v0.31.0"}')):
            self.assertEqual(templates.pocketbase_version(), '0.31.0')
        templates._pocketbase.update(version='', at=0)
        with mock.patch('urllib.request.urlopen', side_effect=OSError('down')):
            self.assertEqual(templates.pocketbase_version('0.29.0'), '0.29.0')
            with self.assertRaises(detect.DetectError):
                templates.pocketbase_version()

    def test_extra_ca(self):
        ca = os.path.join(self.work, 'extra.pem')
        with open(ca, 'w') as f:
            f.write('-----BEGIN CERTIFICATE-----\nEXTRA\n-----END CERTIFICATE-----\n')
        with Repo({'app.py': 'app = Flask(1)', 'requirements.txt': 'flask'}) as root:
            g, text = self.gen('flask', root, ca=ca)
        self.assertIn('COPY --from=olymphost ca.pem /etc/olymphost-ca.pem', text)
        self.assertIn('PIP_CERT=/etc/olymphost-ca.pem', text)
        self.assertIn('EXTRA', fakes.read(os.path.join(g.support, 'ca.pem')))
        with Repo({'app.py': 'app = Flask(1)'}) as root:
            g, text = self.gen('flask', root)
        self.assertNotIn('olymphost-ca', text)

    def test_every_template_has_port_8080(self):
        for stack in ('react', 'static', 'django', 'flask', 'fastapi', 'php', 'pocketbase'):
            text = fakes.read(os.path.join(self.templates, stack, 'Dockerfile'))
            self.assertIn('EXPOSE 8080', text, stack)


if __name__ == '__main__':
    unittest.main()
