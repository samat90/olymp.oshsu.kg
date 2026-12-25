/* How a written answer is entered: pasted and typed characters, typing time and leaving the page.
 * The numbers go to the server with the answer (judge/utils/ai_suspicion.py) and are never shown to the learner.
 *
 *     var signals = AnswerSignals.watch(textarea);       // one field on a page: {pasted, typed, active, hidden}
 *
 *     var tracker = new AnswerSignals.Tracker({skipPaste: fn});   // fn() true: a paste is blocked, not counted
 *     AnswerSignals.watch(textarea, {spent: true});      // also `spent`: ms from the first change to the last
 *     tracker.attach(field);    // again for a new field of the same answer (a question drawn again)
 *     tracker.left();           // the page was hidden while this answer was open
 *     tracker.signals
 *
 * Only single typed characters count towards the typing time: words put in by a phone keyboard or autocomplete
 * are not typing speed. A pause longer than PAUSE is thinking and is not counted.
 */
(function (root) {
    'use strict';
    var PAUSE = 5000;

    function squeezed(text) {
        return String(text || '').replace(/\s+/g, ' ').trim().length;
    }

    function Tracker(options) {
        this.opts = options || {};
        this.signals = {pasted: 0, typed: 0, active: 0, hidden: 0};
        this.last = 0;
        this.started = false;
    }

    Tracker.prototype.now = function () {
        return this.opts.now ? this.opts.now() : Date.now();
    };

    // How long the answer was being written: from its first change to its last one.
    Tracker.prototype.touch = function () {
        if (!this.opts.spent) return;
        var t = this.now();
        if (!this.first) this.first = t;
        this.signals.spent = t - this.first;
    };

    Tracker.prototype.attach = function (field) {
        var self = this;
        field.addEventListener('focus', function () { self.started = true; });
        field.addEventListener('paste', function (e) {
            if (self.opts.skipPaste && self.opts.skipPaste()) return;
            var data = e.clipboardData && e.clipboardData.getData ? e.clipboardData.getData('text') : '';
            self.signals.pasted += squeezed(data);
            self.started = true;
            self.touch();
        });
        field.addEventListener('input', function (e) {
            self.started = true;
            self.touch();
            var type = e.inputType || '';
            if ((type === 'insertText' && e.data && e.data.length === 1) || type === 'insertLineBreak') {
                var t = self.now();
                self.signals.typed += 1;
                if (self.last && t - self.last < PAUSE) self.signals.active += t - self.last;
                self.last = t;
            }
        });
        return this;
    };

    Tracker.prototype.left = function () {
        if (this.started) this.signals.hidden += 1;
        this.last = 0;
    };

    function watch(field, options) {
        var tracker = new Tracker(options).attach(field);
        var doc = field.ownerDocument || root.document;
        doc.addEventListener('visibilitychange', function () {
            if (doc.visibilityState === 'hidden') tracker.left();
        });
        return tracker.signals;
    }

    var api = {Tracker: Tracker, watch: watch, squeezed: squeezed, PAUSE: PAUSE};
    root.AnswerSignals = api;
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : this);
