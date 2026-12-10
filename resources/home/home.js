/* Home page: blocks appear while scrolling and the counters run up once. */
(function () {
    var still = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    var root = document.querySelector('.hm');
    if (!root || still || !('IntersectionObserver' in window)) return;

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
            node.textContent = Math.round(total * (1 - Math.pow(1 - part, 3)));
            if (part < 1) window.requestAnimationFrame(step);
        }
        window.requestAnimationFrame(step);
    });
})();
