/* Flashcards: show the question, flip, mark "know" or "don't know". A card not known comes back once more
 * at the end of the round. Every answer is saved with a plain HTTP request. */
(function () {
    'use strict';
    var root = document.getElementById('st-flash');
    if (!root) return;
    var queue = JSON.parse(document.getElementById('st-batch').textContent);
    var total = queue.length, done = 0, right = 0, flipped = false, again = {};
    var cardButton = document.getElementById('st-card');
    var text = document.getElementById('st-text');
    var hint = document.getElementById('st-hint');
    var grade = document.getElementById('st-answer');

    function show() {
        if (!queue.length) {
            root.hidden = true;
            document.getElementById('st-done').hidden = false;
            document.getElementById('st-right').textContent = right + ' / ' + total;
            return;
        }
        flipped = false;
        text.textContent = queue[0].front;
        cardButton.classList.remove('st-flipped');
        hint.hidden = false;
        grade.hidden = true;
        document.getElementById('st-count').textContent = Math.min(done + 1, total) + ' / ' + total;
        document.getElementById('st-progress').style.width = (100 * done / total) + '%';
    }

    function flip() {
        if (!queue.length) return;
        flipped = !flipped;
        text.textContent = flipped ? queue[0].back : queue[0].front;
        cardButton.classList.toggle('st-flipped', flipped);
        if (flipped) { grade.hidden = false; hint.hidden = true; }
    }

    function save(id, known) {
        if (root.dataset.save !== '1' || !window.fetch) return;
        var lost = document.getElementById('st-lost');
        fetch(root.dataset.url, {method: 'POST', credentials: 'same-origin', keepalive: true,
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': root.dataset.csrf},
            body: JSON.stringify({card: id, known: known})})
            .then(function (r) { lost.hidden = r.ok; })
            .catch(function () { lost.hidden = false; });
    }

    function answer(known) {
        var card = queue.shift();
        if (!card) return;
        if (!again[card.id]) {
            save(card.id, known);
            if (known) right += 1;
        }
        if (!known && !again[card.id]) {
            again[card.id] = true;
            queue.push(card);
        } else {
            done += 1;
        }
        show();
    }

    cardButton.addEventListener('click', flip);
    grade.addEventListener('click', function (e) {
        var button = e.target.closest('button[data-known]');
        if (button) answer(button.dataset.known === '1');
    });
    document.addEventListener('keydown', function (e) {
        if (grade.hidden) return;
        if (e.key === '1' || e.key === 'ArrowLeft') answer(false);
        if (e.key === '2' || e.key === 'ArrowRight') answer(true);
    });
    show();
})();
