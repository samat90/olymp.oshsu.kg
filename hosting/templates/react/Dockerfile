# React, Vue, Vite, Next (static export) and the like: the build output is served by nginx.
FROM node:22-alpine AS build
{{CA}}
WORKDIR /app
COPY {{DEPS}} ./
RUN {{INSTALL}}
COPY . .
{{ARGS}}
{{NODE_OPTIONS}}
RUN {{BUILD}}
RUN mkdir -p /out && for d in dist build out .output/public; do \
        if [ -f "$d/index.html" ]; then cp -a "$d"/. /out/; break; fi; \
    done; \
    test -f /out/index.html || { echo "index.html not found in dist/, build/ or out/ after the build"; exit 1; }

FROM nginx:1.28-alpine
COPY --from=olymphost nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /out /usr/share/nginx/html
EXPOSE 8080
