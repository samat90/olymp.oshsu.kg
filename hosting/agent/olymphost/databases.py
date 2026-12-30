"""A database and a user per project in the shared PostgreSQL and MariaDB, through `docker exec` in their containers.

A project's user reaches only its own database: PostgreSQL databases are closed to PUBLIC, MariaDB grants only
on `p<id>`.*. Dumps are made with the servers' own tools."""
import os
import re
import secrets

from .docker import DockerError

PG_PORT = 5432
MY_PORT = 3306
NAME_RE = re.compile(r'^p\d+$')


class DatabaseError(Exception):
    pass


def name_of(pid):
    return 'p%d' % int(pid)


def url(db):
    # postgresql://, not postgres://: SQLAlchemy 1.4+ refuses the short name; Django, Node and Prisma take both.
    scheme = 'postgresql' if db['engine'] == 'postgres' else 'mysql'
    return '%s://%s:%s@%s:%d/%s' % (scheme, db['user'], db['password'], db['host'], db['port'], db['name'])


def env(db):
    """The variables a project gets for its database."""
    if not db:
        return {}
    values = {'DATABASE_URL': url(db), 'DB_HOST': db['host'], 'DB_PORT': str(db['port']), 'DB_NAME': db['name'],
              'DB_USER': db['user'], 'DB_PASSWORD': db['password']}
    if db['engine'] == 'postgres':
        # What libpq, node-postgres and psql read by themselves.
        values.update({'PGHOST': db['host'], 'PGPORT': str(db['port']), 'PGDATABASE': db['name'],
                       'PGUSER': db['user'], 'PGPASSWORD': db['password']})
    return values


DB_KEYS = ('DATABASE_URL', 'DB_HOST', 'DB_PORT', 'DB_NAME', 'DB_USER', 'DB_PASSWORD', 'DB_CONNECTION', 'DB_DATABASE',
           'DB_USERNAME', 'PGHOST', 'PGPORT', 'PGDATABASE', 'PGUSER', 'PGPASSWORD')


def aliases(db):
    """Names some frameworks (Laravel) read; given only when the user did not set them."""
    if not db:
        return {}
    return {'DB_CONNECTION': 'pgsql' if db['engine'] == 'postgres' else 'mysql', 'DB_DATABASE': db['name'],
            'DB_USERNAME': db['user']}


class Databases:
    def __init__(self, docker, settings):
        self.docker = docker
        self.settings = settings
        self.prepared = set()

    def container(self, engine):
        return self.settings.postgres if engine == 'postgres' else self.settings.mariadb

    # --- running SQL ---
    def _psql(self, sql, database='postgres'):
        rc, out, err = self.docker.exec(self.settings.postgres, ['psql', '-U', 'postgres', '-d', database, '-v',
                                                                 'ON_ERROR_STOP=1', '-qAt'],
                                        input=sql.encode(), timeout=120)
        if rc != 0:
            raise DatabaseError((err or out).decode(errors='replace').strip()[-300:] or 'psql failed')
        return out.decode(errors='replace')

    def _mysql(self, sql):
        command = ['sh', '-c', 'MYSQL_PWD="$(cat %s/mariadb_password)" exec mariadb -uroot -N -B'
                   % self.settings.secrets_dir]
        rc, out, err = self.docker.exec(self.settings.mariadb, command, input=sql.encode(), timeout=120)
        if rc != 0:
            raise DatabaseError((err or out).decode(errors='replace').strip()[-300:] or 'mariadb failed')
        return out.decode(errors='replace')

    def _prepare_postgres(self):
        if 'postgres' in self.prepared:
            return
        # Nobody but the superuser connects to the system databases.
        self._psql('REVOKE CONNECT ON DATABASE postgres FROM PUBLIC;\n'
                   'REVOKE CONNECT ON DATABASE template1 FROM PUBLIC;\n'
                   'REVOKE ALL ON SCHEMA public FROM PUBLIC;\n')
        self.prepared.add('postgres')

    # --- life of a project's database ---
    def ensure(self, pid, engine, current=None):
        """The database of a project, created when missing; `current` is what the state file keeps."""
        if engine not in ('postgres', 'mariadb'):
            return None
        name = name_of(pid)
        if current and current.get('engine') == engine and current.get('password'):
            db = dict(current)
        else:
            db = {'engine': engine, 'name': name, 'user': name, 'password': secrets.token_hex(16)}
        db['host'] = self.container(engine)
        db['port'] = PG_PORT if engine == 'postgres' else MY_PORT
        password = db['password']
        if engine == 'postgres':
            self._prepare_postgres()
            exists = self._psql("SELECT 1 FROM pg_database WHERE datname = '%s';" % name).strip() == '1'
            self._psql(
                "DO $$ BEGIN\n"
                "  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '%(n)s') THEN\n"
                "    CREATE ROLE %(n)s LOGIN PASSWORD '%(p)s' CONNECTION LIMIT 30;\n"
                "  ELSE\n"
                "    ALTER ROLE %(n)s LOGIN PASSWORD '%(p)s';\n"
                "  END IF;\n"
                "END $$;\n" % {'n': name, 'p': password})
            if not exists:
                self._psql('CREATE DATABASE %s OWNER %s;' % (name, name))
            self._psql('REVOKE CONNECT, TEMPORARY ON DATABASE %(n)s FROM PUBLIC;\n'
                       'GRANT CONNECT, TEMPORARY ON DATABASE %(n)s TO %(n)s;\n' % {'n': name})
            self._psql('ALTER SCHEMA public OWNER TO %s;' % name, database=name)
        else:
            self._mysql("CREATE DATABASE IF NOT EXISTS `%(n)s` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;\n"
                        "CREATE USER IF NOT EXISTS '%(n)s'@'%%' IDENTIFIED BY '%(p)s';\n"
                        "ALTER USER '%(n)s'@'%%' IDENTIFIED BY '%(p)s' WITH MAX_USER_CONNECTIONS 30;\n"
                        "GRANT ALL PRIVILEGES ON `%(n)s`.* TO '%(n)s'@'%%';\n" % {'n': name, 'p': password})
        return db

    def drop(self, db):
        if not db:
            return
        name = db['name']
        if not NAME_RE.match(name):
            raise DatabaseError('bad database name')
        if db['engine'] == 'postgres':
            self._psql('DROP DATABASE IF EXISTS %s WITH (FORCE);' % name)
            self._psql('DROP ROLE IF EXISTS %s;' % name)
        else:
            self._mysql("DROP DATABASE IF EXISTS `%(n)s`;\nDROP USER IF EXISTS '%(n)s'@'%%';\n" % {'n': name})

    def dump(self, db, path):
        """A dump of a project's database into `path` (PostgreSQL custom format, MariaDB SQL)."""
        tmp = path + '.part'
        try:
            if db['engine'] == 'postgres':
                self.docker.exec_to_file(self.settings.postgres, ['pg_dump', '-U', 'postgres', '-Fc', '-Z', '6',
                                                                  '--no-owner', db['name']], tmp)
            else:
                self.docker.exec_to_file(self.settings.mariadb, [
                    'sh', '-c', 'MYSQL_PWD="$(cat %s/mariadb_password)" exec mariadb-dump -uroot --single-transaction '
                    '--routines --triggers --databases %s | gzip -6' % (self.settings.secrets_dir, db['name'])], tmp)
            os.replace(tmp, path)
        except DockerError as e:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise DatabaseError(str(e))
        return os.path.getsize(path)

    def restore(self, db, path):
        """The database made again from a dump of `dump`."""
        name = db['name']
        try:
            if db['engine'] == 'postgres':
                self._psql('DROP DATABASE IF EXISTS %s WITH (FORCE);' % name)
                self.ensure(int(name[1:]), 'postgres', db)
                self.docker.exec_from_file(self.settings.postgres, ['pg_restore', '-U', 'postgres', '--no-owner',
                                                                    '--role', name, '-d', name, '--exit-on-error'],
                                           path)
            else:
                self._mysql('DROP DATABASE IF EXISTS `%s`;' % name)
                self.ensure(int(name[1:]), 'mariadb', db)
                self.docker.exec_from_file(self.settings.mariadb, [
                    'sh', '-c', 'gunzip | MYSQL_PWD="$(cat %s/mariadb_password)" mariadb -uroot'
                    % self.settings.secrets_dir], path)
        except DockerError as e:
            raise DatabaseError(str(e))
