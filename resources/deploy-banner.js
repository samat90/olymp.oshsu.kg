/* "The site is being updated": a banner with the time left, on every page that is open while a deploy runs.
 * scripts/deploy.sh writes /static/deploy.json, which nginx gives out even while the site restarts. */
(function () {
    var TEXT = {
        ru: ['Идёт обновление сайта', 'Осталось примерно {t}', 'Почти готово', 'Извините за неудобства.'],
        ky: ['Сайт жаңыртылып жатат', 'Болжол менен {t} калды', 'Дээрлик даяр', 'Ыңгайсыздык үчүн кечирим сурайбыз.'],
        en: ['The site is being updated', 'About {t} left', 'Almost done', 'Sorry for the inconvenience.']
    };
    var text = TEXT[document.documentElement.lang] || TEXT.ru;
    var until = 0, box = null, line = null;

    function draw() {
        var left = until ? Math.round((until - Date.now()) / 1000) : 0;
        // A deploy that never reported its end does not leave the banner for ever.
        if (!until || left < -600) {
            if (box) box.parentNode.removeChild(box);
            box = null;
            return;
        }
        if (!box) {
            box = document.createElement('div');
            box.setAttribute('role', 'status');
            box.style.cssText = 'position:fixed;left:8px;right:8px;bottom:calc(8px + var(--bottom-nav, 0px));z-index:100000;max-width:640px;margin:0 auto;' +
                'padding:12px 16px;border-radius:14px;background:#1e3a5f;color:#fff;text-align:center;' +
                'font:15px/1.45 system-ui,sans-serif;box-shadow:0 10px 30px rgba(0,0,0,.35)';
            var title = document.createElement('b');
            title.textContent = text[0];
            line = document.createElement('div');
            box.appendChild(title);
            box.appendChild(line);
            document.body.appendChild(box);
        }
        var time = Math.floor(left / 60) + ':' + ('0' + (left % 60)).slice(-2);
        line.textContent = (left > 0 ? text[1].replace('{t}', time) : text[2]) + '. ' + text[3];
    }

    function ask() {
        if (document.hidden || !window.fetch) return;
        window.fetch('/static/deploy.json?t=' + Date.now(), {cache: 'no-store'})
            .then(function (reply) {
                // The server's clock counts: a phone with a wrong time still shows the right wait.
                var server = Date.parse(reply.headers.get('Date')) || Date.now();
                return reply.ok ? reply.json().then(function (data) {
                    until = data.until > 0 ? Date.now() + (1000 * data.until - server) : 0;
                    draw();
                }) : null;
            })
            .catch(function () {});
    }

    ask();
    window.setInterval(ask, 45000);
    window.setInterval(draw, 1000);
    document.addEventListener('visibilitychange', ask);
})();
