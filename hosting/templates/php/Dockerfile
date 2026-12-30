# PHP: nginx and php-fpm in one container, Composer, the usual extensions.
FROM php:8.4-fpm-alpine
{{CA}}
COPY --from=mlocati/php-extension-installer:2 /usr/bin/install-php-extensions /usr/local/bin/
RUN apk add --no-cache nginx && install-php-extensions pdo_mysql mysqli pdo_pgsql pgsql gd zip intl opcache
COPY --from=composer:2 /usr/bin/composer /usr/local/bin/composer
COPY --from=olymphost php-fpm.conf /usr/local/etc/php-fpm.d/zz-docker.conf
COPY --from=olymphost php.ini /usr/local/etc/php/conf.d/zz-olymphost.ini
COPY --from=olymphost nginx.conf /etc/nginx/http.d/default.conf
COPY --from=olymphost start.sh /olymphost-start.sh
COPY --from=olymphost link.sh sqlite.list dirs.list /olymphost/
WORKDIR /var/www/html
COPY . .
RUN if [ -f composer.json ]; then \
        composer install --no-dev --no-interaction --prefer-dist --optimize-autoloader --no-progress; \
    fi && chown -R www-data:www-data /var/www/html
EXPOSE 8080
CMD ["sh", "/olymphost-start.sh"]
