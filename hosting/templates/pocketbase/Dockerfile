# PocketBase, the newest release; the data lives in /data/pb_data on the project's volume.
FROM alpine:3.22
ADD https://github.com/pocketbase/pocketbase/releases/download/v{{PB_VERSION}}/pocketbase_{{PB_VERSION}}_linux_{{ARCH}}.zip /tmp/pb.zip
RUN unzip -q /tmp/pb.zip -d /pb && rm /tmp/pb.zip && chmod +x /pb/pocketbase && \
    mkdir -p /pb/pb_public /pb/pb_hooks /pb/pb_migrations
{{COPY_PB}}
EXPOSE 8080
CMD ["/pb/pocketbase", "serve", "--http=0.0.0.0:8080", "--dir=/data/pb_data", "--publicDir=/pb/pb_public", \
     "--hooksDir=/pb/pb_hooks", "--migrationsDir=/pb/pb_migrations"]
