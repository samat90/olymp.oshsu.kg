/* PyLand: sounds made in the browser with WebAudio, so there are no files and no licences. */
(function (root) {
    'use strict';

    var Context = root.AudioContext || root.webkitAudioContext;
    var STORE = 'pyland-muted';
    var context = null;
    var muted = false;
    try { muted = root.localStorage.getItem(STORE) === '1'; } catch (e) { /* private mode */ }

    /** Browsers allow sound only after a click, so the buttons of the page call this first. */
    function unlock() {
        if (!Context || muted) return;
        if (!context) context = new Context();
        if (context.state === 'suspended') context.resume();
    }

    function tone(frequency, seconds, type, volume, glide) {
        if (!context || muted) return;
        var now = context.currentTime;
        var oscillator = context.createOscillator(), gain = context.createGain();
        oscillator.type = type;
        oscillator.frequency.setValueAtTime(frequency, now);
        if (glide) oscillator.frequency.exponentialRampToValueAtTime(glide, now + seconds);
        gain.gain.setValueAtTime(0.0001, now);
        gain.gain.exponentialRampToValueAtTime(volume, now + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + seconds);
        oscillator.connect(gain);
        gain.connect(context.destination);
        oscillator.start(now);
        oscillator.stop(now + seconds + 0.02);
    }

    var EFFECTS = {
        coin: function () {
            tone(988, 0.1, 'square', 0.08);
            setTimeout(function () { tone(1319, 0.18, 'square', 0.08); }, 80);
        },
        jump: function () { tone(300, 0.22, 'triangle', 0.18, 700); },
        bump: function () { tone(140, 0.3, 'sawtooth', 0.16, 60); },
        drum: function () { tone(180, 0.16, 'sine', 0.5, 50); },
        win: function () {
            [523, 659, 784, 1047].forEach(function (f, i) {
                setTimeout(function () { tone(f, 0.22, 'triangle', 0.2); }, i * 110);
            });
        }
    };

    root.PyLand.sound = {
        unlock: unlock,
        note: function (frequency, seconds) { tone(frequency, seconds, 'triangle', 0.22); },
        effect: function (name) { if (EFFECTS[name]) EFFECTS[name](); },
        isMuted: function () { return muted; },
        toggle: function () {
            muted = !muted;
            try { root.localStorage.setItem(STORE, muted ? '1' : '0'); } catch (e) { /* private mode */ }
            unlock();
            return muted;
        }
    };
})(this);
