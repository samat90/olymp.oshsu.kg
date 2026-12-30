#!/bin/sh
cd /app/{{APP_DIR}} || exit 1
/olymphost/link.sh /app
python manage.py migrate --noinput || exit 1
python manage.py collectstatic --noinput > /dev/null || echo "collectstatic failed" >&2
exec gunicorn olymphost_wsgi:application --bind "0.0.0.0:${PORT:-8080}" --workers "${WEB_CONCURRENCY:-2}" \
    --threads 4 --timeout 120 --access-logfile - --forwarded-allow-ips '*'
