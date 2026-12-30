/* The "Games" hub: guests, and everybody while an olympiad runs, see the stars their browser keeps. */
(function (root) {
    'use strict';

    // {level: stars} kept by a game -> levels done and stars, never above what the game has.
    function count(stored, total) {
        var done = 0, stars = 0;
        if (stored && typeof stored === 'object' && !Array.isArray(stored)) {
            Object.keys(stored).forEach(function (id) {
                var value = Math.min(3, Math.max(0, stored[id] | 0));
                if (value) {
                    done++;
                    stars += value;
                }
            });
        }
        return {done: Math.min(done, total), stars: Math.min(stars, 3 * total),
                percent: total > 0 ? Math.round(100 * Math.min(done, total) / total) : 0};
    }

    if (typeof module === 'object' && module.exports) {
        module.exports = {count: count};
        return;
    }

    var cards = root.document.querySelectorAll('.pg-game[data-local]');
    for (var i = 0; i < cards.length; i++) {
        var card = cards[i], stored = null;
        try { stored = JSON.parse(root.localStorage.getItem(card.dataset.local) || 'null'); } catch (e) { stored = null; }
        var found = count(stored, card.dataset.total | 0);
        var shownDone = card.querySelector('[data-done]');
        if (!shownDone || found.done <= (shownDone.textContent | 0)) continue;
        shownDone.textContent = found.done;
        card.querySelector('[data-stars]').textContent = found.stars;
        card.querySelector('.pg-bar span').style.width = found.percent + '%';
    }
})(this);
