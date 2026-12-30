/* PyLand: drawings of the heroes, backgrounds and objects, as SVG text. Own artwork, no files to load.
 * A cell is 60 units; heroes are drawn around (0, 0) facing right.
 */
(function (root) {
    'use strict';

    var CELL = 60;

    function eye(x, y) {
        return '<circle cx="' + x + '" cy="' + y + '" r="4.2" fill="#fff"/><circle cx="' + (x + 1.2) + '" cy="' + y +
            '" r="2.3" fill="#1f2430"/>';
    }

    var HEROES = {
        cat: '<ellipse cx="0" cy="24" rx="18" ry="4" fill="#000" opacity=".18"/>' +
            '<path d="M-14 8q-14-2-12-18" stroke="#f29b38" stroke-width="6" fill="none" stroke-linecap="round"/>' +
            '<ellipse cx="-3" cy="10" rx="15" ry="12" fill="#f29b38"/>' +
            '<rect x="-13" y="17" width="6" height="8" rx="3" fill="#d97e1f"/>' +
            '<rect x="5" y="17" width="6" height="8" rx="3" fill="#d97e1f"/>' +
            '<circle cx="8" cy="-6" r="14" fill="#f7a845"/>' +
            '<path d="M-3-14l1-12 10 8zM11-19l11-6-2 13z" fill="#f7a845"/>' +
            '<path d="M0-17v-5l4 4zM14-18l5-3-1 6z" fill="#ffd9d0"/>' +
            eye(5, -8) + eye(15, -8) +
            '<path d="M11-1l-2.5-2.5h5z" fill="#c94f4f"/>' +
            '<path d="M8 3q3 2.5 6 0" stroke="#7a3d10" stroke-width="1.6" fill="none" stroke-linecap="round"/>' +
            '<path d="M20-3l8-2M20 0l8 2" stroke="#7a3d10" stroke-width="1" stroke-linecap="round"/>',
        camel: '<ellipse cx="0" cy="26" rx="22" ry="4" fill="#000" opacity=".18"/>' +
            '<path d="M-14 10v16M-6 12v14M6 12v14M13 10v16" stroke="#9c6b34" stroke-width="5" stroke-linecap="round"/>' +
            '<path d="M-22 8q0-10 6-13 2-14 9-14t8 11q3-10 9-10t6 13q4 5 0 12-4 8-19 8t-19-7z" fill="#c8914f"/>' +
            '<path d="M12 4q10-2 10-16l7 1q1 20-9 24z" fill="#c8914f"/>' +
            '<ellipse cx="24" cy="-15" rx="9" ry="7" fill="#d7a566"/>' +
            '<path d="M19-20l-2-7 6 4z" fill="#9c6b34"/>' + eye(23, -17) +
            '<path d="M27-11h5" stroke="#6b4520" stroke-width="1.6" stroke-linecap="round"/>' +
            '<path d="M-22 6q-5 4-4 10" stroke="#9c6b34" stroke-width="3" fill="none" stroke-linecap="round"/>' +
            '<path d="M-9-2h14v8H-9z" fill="#c4442f"/><path d="M-9 2l3.5-3 3.5 3 3.5-3 3.5 3" stroke="#ffd76a"' +
            ' stroke-width="1.4" fill="none"/>',
        car: '<ellipse cx="0" cy="22" rx="24" ry="4" fill="#000" opacity=".18"/>' +
            '<path d="M-24 14V2q0-4 5-5l8-11q2-3 6-3h14q4 0 6 3l7 10q6 1 6 6v12q0 4-4 4h-44q-4 0-4-4z" fill="#e5484d"/>' +
            '<path d="M-12-3l7-10q1-1 3-1h4v11z" fill="#bfe6ff"/><path d="M6-14h3q2 0 3 1l7 10H6z" fill="#bfe6ff"/>' +
            '<rect x="22" y="2" width="6" height="5" rx="2" fill="#ffe27a"/>' +
            '<circle cx="-13" cy="17" r="8" fill="#2b2f3a"/><circle cx="15" cy="17" r="8" fill="#2b2f3a"/>' +
            '<circle cx="-13" cy="17" r="3" fill="#cfd5e1"/><circle cx="15" cy="17" r="3" fill="#cfd5e1"/>',
        robot: '<ellipse cx="0" cy="26" rx="17" ry="4" fill="#000" opacity=".18"/>' +
            '<path d="M-7 18v8M7 18v8" stroke="#6b7690" stroke-width="6" stroke-linecap="round"/>' +
            '<rect x="-14" y="0" width="28" height="20" rx="6" fill="#5ab0e8"/>' +
            '<path d="M-15 5q-9 2-8 12M15 5q9 2 8 12" stroke="#6b7690" stroke-width="4" fill="none"' +
            ' stroke-linecap="round"/>' +
            '<rect x="-16" y="-24" width="32" height="22" rx="8" fill="#8fd0f5"/>' +
            '<path d="M0-24v-6" stroke="#6b7690" stroke-width="3"/><circle cx="0" cy="-31" r="3.5" fill="#ffc53d"/>' +
            eye(-4, -14) + eye(8, -14) +
            '<path d="M-3-7h11" stroke="#1f5f8b" stroke-width="2.4" stroke-linecap="round"/>' +
            '<circle cx="-5" cy="10" r="3" fill="#ffc53d"/><circle cx="5" cy="10" r="3" fill="#30a46c"/>'
    };

    var SKIES = {
        meadow: ['#bfe8ff', '#e9f9d9'], desert: ['#ffe9bd', '#ffd58a'], mountains: ['#b9dcff', '#eaf4ff'],
        space: ['#151a3c', '#2c1d55'], sea: ['#9fe3f5', '#3aa8d8'], night: ['#1c2a52', '#35477d']
    };
    var DARK = {space: true, night: true};

    // The same decorations on every visit: a small fixed generator instead of Math.random.
    function noise(seed) {
        return function () {
            seed = (seed * 9301 + 49297) % 233280;
            return seed / 233280;
        };
    }

    function decorations(name, w, h) {
        var rnd = noise(name.length * 977 + w), out = '', i, x, y;
        if (name === 'space' || name === 'night') {
            for (i = 0; i < 45; i++) {
                out += '<circle cx="' + (rnd() * w).toFixed(1) + '" cy="' + (rnd() * h).toFixed(1) + '" r="' +
                    (0.8 + rnd() * 1.6).toFixed(1) + '" fill="#fff" opacity="' + (0.4 + rnd() * 0.6).toFixed(2) + '"/>';
            }
            out += name === 'night'
                ? '<circle cx="' + (w - 55) + '" cy="45" r="24" fill="#ffe9a8"/><circle cx="' + (w - 44) +
                  '" cy="38" r="21" fill="#233463"/>'
                : '<circle cx="' + (w - 60) + '" cy="52" r="26" fill="#d9733c"/><ellipse cx="' + (w - 60) +
                  '" cy="52" rx="42" ry="9" fill="none" stroke="#f3c78b" stroke-width="4"/>';
        } else if (name === 'mountains') {
            for (i = 0; i < 4; i++) {
                x = i * w / 4 - 30;
                y = h * 0.45 + rnd() * h * 0.2;
                out += '<path d="M' + x + ' ' + h + 'L' + (x + w / 6) + ' ' + y + 'L' + (x + w / 3) + ' ' + h +
                    'z" fill="#8fb3a0" opacity=".55"/><path d="M' + (x + w / 6 - 22) + ' ' + (y + (h - y) * 0.17) +
                    'L' + (x + w / 6) + ' ' + y + 'L' + (x + w / 6 + 22) + ' ' + (y + (h - y) * 0.17) +
                    'l-11-4-11 6-11-6z" fill="#fff" opacity=".9"/>';
            }
        } else if (name === 'desert') {
            out += '<circle cx="' + (w - 50) + '" cy="45" r="24" fill="#ffb020" opacity=".8"/>' +
                '<path d="M0 ' + h * 0.75 + 'q' + w / 4 + '-60 ' + w / 2 + ' 0t' + w / 2 + ' 0V' + h + 'H0z" fill="#f3bf6b"' +
                ' opacity=".55"/>';
        } else if (name === 'sea') {
            for (y = 30; y < h; y += 55) {
                for (x = (y % 110 ? 10 : 50); x < w; x += 110) {
                    out += '<path d="M' + x + ' ' + y + 'q9-8 18 0t18 0" stroke="#fff" stroke-width="2.5" fill="none"' +
                        ' opacity=".6" stroke-linecap="round"/>';
                }
            }
        } else {
            for (i = 0; i < 26; i++) {
                x = rnd() * w;
                y = h * 0.2 + rnd() * h * 0.8;
                out += i % 4
                    ? '<path d="M' + x + ' ' + y + 'l3-9 3 9 3-7 2 7" stroke="#7fbf62" stroke-width="2" fill="none"' +
                      ' opacity=".7"/>'
                    : '<circle cx="' + x + '" cy="' + y + '" r="3.5" fill="' + (i % 8 ? '#ff9ec2' : '#ffd23f') +
                      '" opacity=".8"/>';
            }
        }
        return out;
    }

    function background(name, w, h) {
        var sky = SKIES[name] || SKIES.meadow;
        return '<defs><linearGradient id="pl-sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="' + sky[0] +
            '"/><stop offset="1" stop-color="' + sky[1] + '"/></linearGradient></defs>' +
            '<rect width="' + w + '" height="' + h + '" fill="url(#pl-sky)"/>' + decorations(name, w, h);
    }

    var ITEMS = {
        wall: '<path d="M-26 22q-4-22 10-30 6-16 22-10 16 0 18 18 8 14-2 22z" fill="#8a8f9c"/>' +
            '<path d="M-14-6q6-12 18-8M8 2q10 2 12 12" stroke="#b9bec9" stroke-width="3" fill="none"' +
            ' stroke-linecap="round"/>',
        coin: '<circle r="14" fill="#ffc53d" stroke="#c98a0c" stroke-width="3"/><circle r="7" fill="none"' +
            ' stroke="#fff3c4" stroke-width="2.5"/>',
        trap: '<ellipse cx="0" cy="12" rx="24" ry="11" fill="#3b2a22"/>' +
            '<path d="M-18 14l5-16 5 16zM-5 16l5-18 5 18zM8 14l5-16 5 16z" fill="#cfd5e1" stroke="#6b7690"' +
            ' stroke-width="1"/>',
        flag: '<path d="M-10 26V-24" stroke="#6b4520" stroke-width="5" stroke-linecap="round"/>' +
            '<path d="M-8-24q10-6 18 0t14 0v20q-6 6-14 0t-18 0z" fill="#e5484d"/>' +
            '<circle cx="6" cy="-14" r="6" fill="#ffd23f"/>'
    };

    var STAMPS = {
        star: '<path d="M0-20l6 13 14 1-11 10 4 15-13-8-13 8 4-15-11-10 14-1z"/>',
        heart: '<path d="M0 17C-30-3-16-24 0-9 16-24 30-3 0 17z"/>',
        flower: '<circle cx="0" cy="-11" r="8"/><circle cx="11" cy="-3" r="8"/><circle cx="7" cy="10" r="8"/>' +
            '<circle cx="-7" cy="10" r="8"/><circle cx="-11" cy="-3" r="8"/><circle r="6" fill="#ffd23f"/>',
        tree: '<rect x="-4" y="4" width="8" height="18" fill="#8a5a33"/><path d="M0-24l16 22H-16z" fill="#2f9e5f"/>' +
            '<path d="M0-12l19 22H-19z" fill="#36b06b"/>',
        circle: '<circle r="15"/>',
        square: '<rect x="-14" y="-14" width="28" height="28" rx="4"/>',
        yurt: '<path d="M-24 20V0q10-20 24-22 14 2 24 22v20z" fill="#f4ede0" stroke="#8a6a45" stroke-width="2"/>' +
            '<path d="M-24 1h48" stroke="#c4442f" stroke-width="4"/><path d="M-6 20V8h12v12z" fill="#c4442f"/>' +
            '<circle cx="0" cy="-20" r="4" fill="#8a6a45"/>',
        mountain: '<path d="M-25 20L0-22l25 42z" fill="#6f8fa8"/><path d="M-9-7L0-22l9 15-5-3-4 4-4-4z" fill="#fff"/>'
    };

    function stamp(shape, color) {
        return '<g fill="' + color + '">' + (STAMPS[shape] || STAMPS.star) + '</g>';
    }

    var api = {CELL: CELL, HEROES: HEROES, ITEMS: ITEMS, background: background, stamp: stamp, DARK: DARK};
    root.PyLand = root.PyLand || {};
    root.PyLand.art = api;
})(this);
