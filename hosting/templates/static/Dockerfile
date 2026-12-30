# HTML, CSS and JS as they are.
FROM nginx:1.28-alpine
COPY --from=olymphost nginx.conf /etc/nginx/conf.d/default.conf
COPY {{ROOT}} /usr/share/nginx/html/
EXPOSE 8080
