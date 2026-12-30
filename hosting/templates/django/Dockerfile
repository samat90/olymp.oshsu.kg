# Django: gunicorn, static files by whitenoise, the database from DATABASE_URL.
FROM python:3.13-slim
{{CA}}
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore
WORKDIR /app
{{COPY_DEPS}}
RUN {{INSTALL}}
RUN pip install gunicorn whitenoise "psycopg[binary]" psycopg2-binary django
COPY . .
COPY --from=olymphost . /olymphost/
ENV DJANGO_SETTINGS_MODULE=olymphost_settings OLYMPHOST_SETTINGS={{SETTINGS}} PYTHONPATH=/olymphost:/app/{{APP_DIR}}
EXPOSE 8080
CMD ["sh", "/olymphost/start.sh"]
