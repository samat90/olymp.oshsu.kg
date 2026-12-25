/* PyLand: small pictures on the list pages, and the stars a guest has earned in this browser. */
(function () {
    'use strict';
    var art = window.PyLand && window.PyLand.art;

    // The drawings are the fixed artwork of art.js; the attributes only pick one of them.
    function picture(box, hero, background, width) {
        var heroArt = art.HEROES[hero] || art.HEROES.cat;
        box.innerHTML = '<svg viewBox="0 0 ' + width + ' 120" preserveAspectRatio="xMidYMid slice">' +
            art.background(background, width, 120) +
            '<g transform="translate(' + width / 2 + ' 70) scale(1.3)">' + heroArt + '</g></svg>';
    }

    if (art) {
        var thumbs = document.querySelectorAll('.pg-thumb');
        for (var i = 0; i < thumbs.length; i++) {
            picture(thumbs[i], thumbs[i].dataset.hero, thumbs[i].dataset.background, 220);
        }
        var banner = document.getElementById('pg-art');
        if (banner) {
            banner.innerHTML = '<svg viewBox="0 0 360 200" preserveAspectRatio="xMidYMid slice">' +
                art.background('mountains', 360, 200) +
                '<g transform="translate(70 150) scale(1.5)">' + art.HEROES.cat + '</g>' +
                '<g transform="translate(180 140) scale(1.8)">' + art.HEROES.camel + '</g>' +
                '<g transform="translate(290 155) scale(1.4)">' + art.HEROES.robot + '</g></svg>';
        }
    }

    var done = document.getElementById('pg-done');
    var stored = null;
    try { stored = JSON.parse(window.localStorage.getItem('pyland:0:stars') || 'null'); } catch (e) { return; }
    // Signed-in users get these numbers from the server.
    if (!stored || !done || (window.user && window.user.id)) return;
    var count = 0, stars = 0, worlds = {};
    Object.keys(stored).forEach(function (id) {
        var value = Math.min(3, Math.max(0, stored[id] | 0));
        if (!value) return;
        count++;
        stars += value;
        var world = id.split('-')[0];
        worlds[world] = (worlds[world] || 0) + 1;
        var link = document.querySelector('[data-level="' + String(id).replace(/[^0-9-]/g, '') + '"]');
        if (link) {
            link.classList.add('done');
            link.querySelector('.pg-level-stars').textContent = '★'.repeat(value) + '☆'.repeat(3 - value);
        }
    });
    done.textContent = count;
    document.getElementById('pg-stars').textContent = stars;
    Object.keys(worlds).forEach(function (world) {
        var el = document.querySelector('[data-world="' + String(world).replace(/\D/g, '') + '"]');
        if (el) el.textContent = worlds[world];
    });
})();
