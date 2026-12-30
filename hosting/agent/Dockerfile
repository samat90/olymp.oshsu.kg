# The agent: the docker CLI with buildx and git from the docker image, Python from the official Python image of
# the same Alpine release (nothing is downloaded while building).
FROM python:3.13.18-alpine3.25 AS python

FROM docker:29.10.2-cli
COPY --from=python /usr/local/ /usr/local/
COPY --from=python /usr/lib/libbz2.so.1* /usr/lib/libffi.so.8* /usr/lib/libgdbm.so.6* /usr/lib/libgdbm_compat.so.4* \
     /usr/lib/liblzma.so.5* /usr/lib/libpanelw.so.6* /usr/lib/libreadline.so.8* /usr/lib/libsqlite3.so.0* \
     /usr/lib/libuuid.so.1* /usr/lib/
COPY templates /opt/olymphost/templates
COPY agent/olymphost /opt/olymphost/olymphost
# BUILDX_CONFIG: the build container is remembered across updates of the agent.
ENV PYTHONPATH=/opt/olymphost PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 BUILDX_CONFIG=/state/buildx
RUN python3 -c "import ssl, json, sqlite3, hashlib; import olymphost.agent" && git --version > /dev/null
EXPOSE 8090
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
    CMD python3 -c "import socket; socket.create_connection(('127.0.0.1', 8090), 4)"
ENTRYPOINT ["python3", "-m", "olymphost"]
CMD ["run"]
