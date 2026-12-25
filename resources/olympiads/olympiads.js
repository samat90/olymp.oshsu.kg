// Countdown on the olympiads page: to the start, then to the end of the nearest monthly olympiad.
(function () {
    var box = document.querySelector('.ol-countdown');
    if (!box) return;
    var start = Date.parse(box.dataset.start), end = Date.parse(box.dataset.end);
    function pad(n) { return (n < 10 ? '0' : '') + n; }
    function tick() {
        var now = Date.now(), target = now < start ? start : end;
        if (now >= end) { box.textContent = ''; return; }
        var s = Math.floor((target - now) / 1000), d = Math.floor(s / 86400);
        s -= d * 86400;
        var text = (now < start ? box.dataset.soon : box.dataset.running) + ': ';
        if (d) text += d + ' ' + box.dataset.days + ' ';
        box.textContent = text + pad(Math.floor(s / 3600)) + ':' + pad(Math.floor(s % 3600 / 60)) + ':' + pad(s % 60);
        setTimeout(tick, 1000);
    }
    tick();
})();
