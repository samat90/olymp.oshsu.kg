# FastAPI: uvicorn with the application found in the code.
FROM python:3.13-slim
{{CA}}
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore
WORKDIR /app
{{COPY_DEPS}}
RUN {{INSTALL}}
RUN pip install "uvicorn[standard]" fastapi
COPY . .
COPY --from=olymphost link.sh sqlite.list dirs.list /olymphost/
EXPOSE 8080
CMD /olymphost/link.sh; exec uvicorn '{{TARGET}}' --host 0.0.0.0 --port "${PORT:-8080}" --proxy-headers \
    --no-server-header --forwarded-allow-ips '*'
