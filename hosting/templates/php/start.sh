#!/bin/sh
mkdir -p /run/nginx
/olymphost/link.sh /var/www/html www-data
php-fpm -D || exit 1
exec nginx -g 'daemon off;'
