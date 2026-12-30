import json
import os
import shutil
import tempfile
import unittest

import fakes  # noqa: F401
from olymphost import detect


class Repo:
    def __init__(self, files):
        self.root = tempfile.mkdtemp(prefix='olymphost-repo-')
        for name, text in files.items():
            path = os.path.join(self.root, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'wb' if isinstance(text, bytes) else 'w') as f:
                f.write(text)

    def __enter__(self):
        return self.root

    def __exit__(self, *args):
        shutil.rmtree(self.root)


def pkg(deps=None, scripts=None):
    return json.dumps({'name': 'x', 'dependencies': deps or {}, 'scripts': scripts or {}})


class StackTest(unittest.TestCase):
    def check(self, files, expected):
        with Repo(files) as root:
            self.assertEqual(detect.stack(root), expected, files)

    def test_stacks(self):
        self.check({'Dockerfile': 'FROM x', 'manage.py': ''}, 'docker')
        self.check({'manage.py': '', 'requirements.txt': 'Django'}, 'django')
        self.check({'package.json': pkg({'react': '18'}, {'build': 'vite build'})}, 'react')
        self.check({'package.json': pkg({'next': '14'}, {'build': 'next build'}),
                    'next.config.mjs': "export default { output: 'export' }"}, 'react')
        self.check({'package.json': pkg({'next': '14'}, {'build': 'next build', 'start': 'next start'})}, 'node')
        self.check({'package.json': pkg({'express': '4'})}, 'node')
        self.check({'package.json': pkg({'nodemon': '3'}, {'start': 'nodemon server.js'})}, 'node')
        self.check({'package.json': pkg({}), 'index.js': 'require("http")'}, 'node')
        self.check({'app.py': 'from flask import Flask\napp = Flask(__name__)\n'}, 'flask')
        self.check({'main.py': 'from fastapi import FastAPI\napp = FastAPI()\n'}, 'fastapi')
        self.check({'site/manage.py': 'execute_from_command_line(sys.argv)', 'requirements.txt': 'django'}, 'django')
        self.check({'requirements.txt': 'fastapi==0.110\nuvicorn'}, 'fastapi')
        self.check({'requirements.txt': 'Flask>=3\n'}, 'flask')
        self.check({'pyproject.toml': '[project]\ndependencies = ["flask"]'}, 'flask')
        self.check({'requirements.txt': 'flask-cors\nfastapi'}, 'fastapi')
        self.check({'composer.json': '{}'}, 'php')
        self.check({'index.php': '<?php echo 1;'}, 'php')
        self.check({'public/index.php': '<?php'}, 'php')
        self.check({'index.html': '<p>'}, 'static')
        self.check({'public/index.html': '<p>'}, 'static')
        self.check({'package.json': pkg({}, {'build': 'webpack'})}, 'react')

    def test_flask_cors_alone_is_not_flask_lookalike(self):
        with Repo({'requirements.txt': 'flask-cors\n', 'index.html': ''}) as root:
            self.assertEqual(detect.stack(root), 'static')

    def test_unknown(self):
        with Repo({'README.md': 'hi'}) as root:
            with self.assertRaises(detect.DetectError):
                detect.stack(root)

    def test_server_with_html_is_node(self):
        self.check({'package.json': pkg({'express': '4'}, {'start': 'node .'}), 'index.html': ''}, 'node')
        self.check({'package.json': pkg({}, {'test': 'jest'}), 'index.html': ''}, 'static')

    def test_node_details(self):
        with Repo({'package.json': pkg({'express': '4'}), 'server.js': 'app.listen(3000)'}) as root:
            self.assertEqual(detect.node_start(root), 'node server.js')
            self.assertEqual(detect.node_port(root), 3000)
        with Repo({'package.json': pkg({'express': '4'}, {'start': 'node app.js'}),
                   'app.js': 'app.listen(process.env.PORT || 3000)'}) as root:
            self.assertEqual(detect.node_start(root), 'npm start')
            self.assertEqual(detect.node_port(root), 8080)
        with Repo({'package.json': pkg({'express': '4'})}) as root:
            with self.assertRaises(detect.DetectError):
                detect.node_start(root)

    def test_sqlite_paths(self):
        with Repo({'app.py': "engine = create_engine('sqlite:///./sql_app.db')\nX = 'sqlite:////app/data/x.db'",
                   'site.db': '', 'data/keep.db': '', 'db/init.js': "new sqlite3.Database('./db/shop.sqlite')",
                   'bad.py': "open('../secret.db')"}) as root:
            self.assertEqual(detect.sqlite_paths(root), ['db/shop.sqlite', 'site.db', 'sql_app.db'])

    def test_sqlite_paths_php(self):
        files = {
            'index.php': "$db = new PDO('sqlite:data.sqlite');\n$b = new PDO('sqlite:' . __DIR__ . '/app.db');",
            'inc/db.php': "$c = new SQLite3(dirname(__DIR__) . '/main.db'); $d = new PDO('sqlite:local.db');",
            'lib/x.php': "$e = new PDO('sqlite:/var/www/html/abs.sqlite'); $f = new PDO('sqlite:/tmp/t.db');",
            'data/seed.db': '', 'uploads/old.db': '',
        }
        with Repo(files) as root:
            self.assertEqual(detect.sqlite_paths(root, '', '/var/www/html/'),
                             ['abs.sqlite', 'app.db', 'data.sqlite', 'inc/local.db', 'local.db', 'main.db'])
        # A name built from a constant: only where its folder exists, no stray public/storage or src/storage.
        with Repo({'public/index.php': '', 'src/Db.php': "const F = 'storage/notes.sqlite';", 'x/a.db': ''}) as root:
            self.assertEqual(detect.sqlite_paths(root, 'public', '/var/www/html/'), ['x/a.db'])
        with Repo({'public/index.php': "new PDO('sqlite:../db/app.sqlite');", 'db/.keep': ''}) as root:
            self.assertEqual(detect.sqlite_paths(root, 'public', '/var/www/html/'), ['db/app.sqlite'])

    def test_pyproject(self):
        with Repo({'pyproject.toml': '[tool.poetry.dependencies]\npython = "^3.11"\nflask = "^3.0"\n'
                                     'requests = "*"\n'}) as root:
            self.assertEqual(detect.pyproject_dependencies(root), ['flask>=3.0', 'requests'])
            self.assertEqual(detect.python_install(root), 'pip install -r /olymphost/requirements.txt')


class DetailsTest(unittest.TestCase):
    def test_flask_targets(self):
        with Repo({'app.py': 'from flask import Flask\napp = Flask(__name__)\n'}) as root:
            self.assertEqual(detect.app_target(root, 'Flask'), 'app:app')
        with Repo({'web/__init__.py': 'import flask\ndef create_app():\n    return flask.Flask(__name__)\n'}) as root:
            self.assertEqual(detect.app_target(root, 'Flask'), 'web:create_app()')
        with Repo({'server.py': 'from flask import Flask\napplication = Flask("x")\n',
                   'tests/test_app.py': 'app = Flask(1)'}) as root:
            self.assertEqual(detect.app_target(root, 'Flask'), 'server:application')

    def test_fastapi_targets(self):
        with Repo({'app/main.py': 'from fastapi import FastAPI\napi: FastAPI = FastAPI()\n',
                   'app/__init__.py': ''}) as root:
            self.assertEqual(detect.app_target(root, 'FastAPI'), 'app.main:api')
        with Repo({'main.py': 'import fastapi\napp = fastapi.FastAPI(title="x")\n'}) as root:
            self.assertEqual(detect.app_target(root, 'FastAPI'), 'main:app')
        with Repo({'main.py': 'print(1)'}) as root:
            with self.assertRaises(detect.DetectError):
                detect.app_target(root, 'FastAPI')

    def test_django_settings(self):
        manage = "import os\nos.environ.setdefault('DJANGO_SETTINGS_MODULE', 'site_conf.settings')\n"
        with Repo({'manage.py': manage}) as root:
            self.assertEqual(detect.django_settings(root), 'site_conf.settings')
        with Repo({'manage.py': '', 'proj/settings.py': ''}) as root:
            self.assertEqual(detect.django_settings(root), 'proj.settings')

    def test_dockerfile_port(self):
        with Repo({'Dockerfile': 'FROM a AS b\nEXPOSE 9000\nFROM c\nEXPOSE 3000/tcp\n'}) as root:
            self.assertEqual(detect.dockerfile_port(root), 3000)
        with Repo({'Dockerfile': 'FROM c\nEXPOSE 3000 8080\n'}) as root:
            self.assertEqual(detect.dockerfile_port(root), 8080)
        with Repo({'Dockerfile': 'FROM c\n'}) as root:
            self.assertEqual(detect.dockerfile_port(root), 8080)

    def test_installs(self):
        with Repo({'package.json': '{}', 'yarn.lock': ''}) as root:
            self.assertIn('yarn install', detect.node_install(root))
            self.assertEqual(detect.node_build(root), 'yarn build')
        with Repo({'package.json': '{}', 'package-lock.json': ''}) as root:
            self.assertEqual(detect.node_install(root), 'npm ci')
        with Repo({'package.json': '{}'}) as root:
            self.assertEqual(detect.node_install(root), 'npm install')
        with Repo({'requirements.txt': ''}) as root:
            self.assertEqual(detect.python_install(root), 'pip install -r requirements.txt')
        with Repo({'pyproject.toml': ''}) as root:
            self.assertEqual(detect.python_install(root), 'pip install .')
        with Repo({}) as root:
            self.assertEqual(detect.python_install(root), 'true')

    def test_roots(self):
        with Repo({'dist/index.html': ''}) as root:
            self.assertEqual(detect.static_root(root), 'dist')
        with Repo({'public/index.php': '', 'composer.json': ''}) as root:
            self.assertEqual(detect.php_root(root), 'public')
        with Repo({'index.php': ''}) as root:
            self.assertEqual(detect.php_root(root), '')

    def test_frontend_env(self):
        self.assertEqual(detect.frontend_env({'VITE_API': '1', 'SECRET': '2', 'REACT_APP_X': '3'}),
                         {'VITE_API': '1', 'REACT_APP_X': '3'})


if __name__ == '__main__':
    unittest.main()


class DriversTest(unittest.TestCase):
    def check(self, files, expected):
        with Repo(files) as root:
            self.assertEqual(detect.db_drivers(root), expected, files)

    def test_drivers(self):
        self.check({'requirements.txt': 'fastapi\nsqlalchemy>=2\n'}, [])
        self.check({'requirements.txt': 'Flask\npsycopg2-binary==2.9\n'}, ['postgres'])
        self.check({'pyproject.toml': 'dependencies = ["asyncpg", "PyMySQL"]'}, ['mysql', 'postgres'])
        self.check({'package.json': pkg({'express': '4', 'pg': '8'})}, ['postgres'])
        self.check({'package.json': pkg({'mysql2': '3'})}, ['mysql'])
        self.check({'package.json': pkg({'@prisma/client': '5'}),
                    'prisma/schema.prisma': 'datasource db {\n  provider = "postgresql"\n}'}, ['postgres'])
        self.check({'package.json': pkg({'@prisma/client': '5'}),
                    'prisma/schema.prisma': 'datasource db {\n  provider = "sqlite"\n}'}, [])
        self.check({'go.mod': 'require github.com/jackc/pgx/v5 v5.5.0'}, ['postgres'])
        self.check({'requirements.txt': 'pgcli-helpers\n'}, [])
        with Repo({'manage.py': ''}) as root:
            self.assertEqual(detect.db_drivers(root, 'django'), ['postgres'])
        with Repo({'manage.py': '', 'db.sqlite3': 'x'}) as root:
            self.assertEqual(detect.db_drivers(root, 'django'), [])
        with Repo({'site/manage.py': 'execute_from_command_line()', 'site/db.sqlite3': 'x'}) as root:
            self.assertEqual(detect.db_drivers(root, 'django'), [])
