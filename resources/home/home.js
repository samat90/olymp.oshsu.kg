/* Home page: blocks appear while scrolling and the counters run up once. */
(function () {
    var still = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    var root = document.querySelector('.hm');
    if (!root) return;

    // The sky above the mountain: the sun by day (highest at noon), the moon by night, by the visitor's clock.
    var hero = root.querySelector('.hm-hero');
    var SUNRISE = 6, SUNSET = 19;
    function sky(rise) {
        var now = new Date();
        var hour = now.getHours() + now.getMinutes() / 60;
        var day = hour >= SUNRISE && hour < SUNSET;
        var part = day ? (hour - SUNRISE) / (SUNSET - SUNRISE) : ((hour - SUNSET + 24) % 24) / (24 - SUNSET + SUNRISE);
        var body = hero.querySelector(day ? '.hm-sun' : '.hm-moon');
        // The arc leans to the right, so that at noon it does not stand behind the title.
        body.style.left = (30 + 65 * part) + '%';
        var top = (76 - 60 * Math.sin(Math.PI * part)) + '%';
        var phase = 'day';
        if (!day) phase = 'night';
        else if (hour < SUNRISE + 2) phase = 'dawn';
        else if (hour >= SUNSET - 2) phase = 'dusk';
        hero.setAttribute('data-sky', phase);
        // When the page opens, the sun or the moon comes up from behind the mountain.
        if (rise && !still) {
            body.style.transition = 'none';
            body.style.top = '105%';
            void body.offsetWidth;
            body.style.transition = '';
        }
        body.style.top = top;
    }
    if (hero) {
        sky(true);
        window.setInterval(sky, 60000);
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
