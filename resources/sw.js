/* Service worker of the site (served at /sw.js by judge.views.push): push notifications of new private messages
 * and notifications, also with the site closed (judge.utils.webpush).
 *
 * A site window in front gets the push as a message (resources/push.js: the counts, the sound, the open dialog) and
 * no system notification. Safari always wants the notification shown, so there it is shown in any case.
 * A tap on a notification opens its page in a window of the site that is already open, or in a new one.
 * Nothing is cached: pages always come from the server.
 */
'use strict';

var SAFARI = /^((?!chrome|chromium|crios|fxios|edg|android).)*safari/i.test(self.navigator.userAgent || '');

self.addEventListener('install', function () { self.skipWaiting(); });
self.addEventListener('activate', function (event) { event.waitUntil(self.clients.claim()); });

function read(event) {
    if (!event.data) return {};
    try { return event.data.json() || {}; } catch (e) { return {body: event.data.text()}; }
}

self.addEventListener('push', function (event) {
    var data = read(event);
    event.waitUntil(self.clients.matchAll({type: 'window', includeUncontrolled: true}).then(function (list) {
        var front = false;
        list.forEach(function (client) {
            if (client.focused) front = true;
            try { client.postMessage({olympPush: data}); } catch (e) { /* closed meanwhile */ }
        });
        if (front && !SAFARI) return null;
        return self.registration.showNotification(data.title || 'OshSU Olymp', {
            body: data.body || '',
            tag: data.tag || undefined,
            renotify: !!data.tag,
            icon: data.icon || '/web-app-manifest-192x192.png',
            badge: data.badge || undefined,
            silent: !!data.silent,
            timestamp: data.time || Date.now(),
            data: {url: data.url || '/'}
        });
    }));
});

self.addEventListener('notificationclick', function (event) {
    event.notification.close();
    var url = new URL((event.notification.data && event.notification.data.url) || '/', self.location.origin).href;
    event.waitUntil(self.clients.matchAll({type: 'window', includeUncontrolled: true}).then(function (list) {
        for (var i = 0; i < list.length; i++) {
            var client = list[i];
            if (client.url === url && client.focus) return client.focus();
        }
        for (var j = 0; j < list.length; j++) {
            if (list[j].navigate && list[j].focus) {
                return list[j].focus().then(function (c) { return (c || list[j]).navigate(url); });
            }
        }
        return self.clients.openWindow ? self.clients.openWindow(url) : null;
    }));
});

/* A page says what the person has seen: its notifications are taken away (an opened dialog, the notifications page). */
self.addEventListener('message', function (event) {
    var d = event.data || {};
    if (!d.closeTag && !d.closeKind) return;
    event.waitUntil(self.registration.getNotifications().then(function (list) {
        list.forEach(function (n) {
            if ((d.closeTag && n.tag === d.closeTag) || (d.closeKind && String(n.tag || '').indexOf(d.closeKind) === 0)) {
                n.close();
            }
        });
    }));
});
