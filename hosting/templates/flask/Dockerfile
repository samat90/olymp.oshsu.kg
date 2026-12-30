# Flask: gunicorn with the application found in the code.
FROM python:3.13-slim
{{CA}}
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore
WORKDIR /app
{{COPY_DEPS}}
RUN {{INSTALL}}
RUN pip install gunicorn flask
COPY . .
COPY --from=olymphost link.sh sqlite.list dirs.list /olymphost/
EXPOSE 8080
CMD /olymphost/link.sh; exec gunicorn --bind "0.0.0.0:${PORT:-8080}" --workers "${WEB_CONCURRENCY:-2}" --threads 4 \
    --timeout 120 --access-logfile - --forwarded-allow-ips '*' '{{TARGET}}'
