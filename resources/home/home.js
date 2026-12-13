/* Home page: blocks appear while scrolling and the counters run up once. */
(function () {
    var still = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    var root = document.querySelector('.hm');
    if (!root) return;

    // The sky above the mountain follows the real sunrise and sunset in Osh (sun.js): the sun by day, the moon by night.
    var hero = root.querySelector('.hm-hero');
    function sky(rise) {
        var now = window.OshSky.skyAt(Date.now());
        var body = hero.querySelector(now.body === 'sun' ? '.hm-sun' : '.hm-moon');
        // The arc leans to the right, so that at noon it does not stand behind the title.
        body.style.left = (30 + 65 * now.part) + '%';
        var top = (76 - 60 * Math.sin(Math.PI * now.part)) + '%';
        hero.setAttribute('data-body', now.body);
        hero.setAttribute('data-sky', now.phase);
        hero.style.background = 'linear-gradient(165deg, ' + now.colours[0] + ' 0%, ' + now.colours[1] + ' 55%, '
            + now.colours[2] + ' 100%)';
        // The clouds are painted in the colour of this sky (home.css, --hm-cloud-sky).
        hero.style.setProperty('--hm-cloud-sky', now.colours[1]);
        // When the page opens, the sun or the moon comes up from behind the mountain.
        if (rise && !still) {
            body.style.transition = 'none';
            body.style.top = '105%';
            void body.offsetWidth;
            body.style.transition = '';
        }
        body.style.top = top;
    }
    if (hero && window.OshSky) {
        sky(true);
        window.setInterval(sky, 60000);
    }

    // The weather in Osh: the server asks the weather service, the open page asks the server every ten minutes.
    function weather() {
        if (document.hidden) return;
        window.fetch(hero.getAttribute('data-weather-url'), {credentials: 'same-origin'})
            .then(function (reply) { return reply.ok ? reply.json() : null; })
            .then(function (data) { if (data) hero.setAttribute('data-weather', data.weather); })
            .catch(function () {});
    }
    if (hero && window.fetch && !hero.hasAttribute('data-weather-forced')) {
        weather();
        window.setInterval(weather, 600000);
        document.addEventListener('visibilitychange', weather);
    }

    // Thousands are separated by a thin unbreakable space: 12 067.
    function spaced(value) {
        return String(value).replace(/\B(?=(\d{3})+(?!\d))/g, '\u00a0');
    }

    // The numbers stay fresh while the page is open: once a minute, and only in a visible tab.
    var counts = root.querySelector('.hm-counts[data-url]');
    if (counts && window.fetch) {
        window.setInterval(function () {
            if (document.hidden) return;
            window.fetch(counts.getAttribute('data-url'), {credentials: 'same-origin'})
                .then(function (reply) { return reply.ok ? reply.json() : null; })
                .then(function (data) {
                    if (!data) return;
                    Array.prototype.forEach.call(counts.querySelectorAll('[data-key]'), function (node) {
                        var value = spaced(data[node.getAttribute('data-key')]);
                        if (node.textContent === value) return;
                        node.textContent = value;
                        node.classList.remove('hm-new');
                        void node.offsetWidth;
                        node.classList.add('hm-new');
                    });
                })
                .catch(function () {});
        }, 60000);
    }
    if (still || !('IntersectionObserver' in window)) return;

    var seen = new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) {
            if (!entry.isIntersecting) return;
            entry.target.classList.add('hm-in');
            seen.unobserve(entry.target);
        });
    }, {rootMargin: '0px 0px -40px 0px'});
    Array.prototype.forEach.call(root.querySelectorAll('.hm-reveal'), function (block) {
        // What is already on the screen stays as it is: no flash on load.
        if (block.getBoundingClientRect().top < window.innerHeight) return;
        block.classList.add('hm-wait');
        seen.observe(block);
    });

    Array.prototype.forEach.call(root.querySelectorAll('[data-count]'), function (node) {
        var total = parseInt(node.getAttribute('data-count'), 10);
        var start = null;
        if (!total) return;
        function step(now) {
            if (start === null) start = now;
            var part = Math.min((now - start) / 900, 1);
            node.textContent = spaced(Math.round(total * (1 - Math.pow(1 - part, 3))));
            if (part < 1) window.requestAnimationFrame(step);
        }
        window.requestAnimationFrame(step);
    });
})();
