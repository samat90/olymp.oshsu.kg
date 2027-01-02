/* Site-wide confirmation window and short notices (toasts).
 *
 *   OlympUI.confirm(text, {yes, no, danger, alone}) -> Promise<boolean>   alone: only the "yes" button
 *   OlympUI.toast(text, kind)                 kind: 'success' (default), 'error', 'info'
 *   OlympUI.ask(text, {value, placeholder, multiline, readonly, yes, no, max}) -> Promise<string|null>
 *                                             a field in the same window; null when cancelled
 *
 * Declarative use, no script on the page needed:
 *   <form data-confirm="Удалить?">                  asks before the form is sent;
 *   <button type="submit" data-confirm="...">        asks only when this button sends the form;
 *   <a data-confirm="..."> / <button data-confirm>   asks before the click goes through;
 *   data-confirm-if="selector" on the form           asks only when the form has a match
 *                                                    (e.g. a ticked "delete" box);
 *   data-confirm-yes="Удалить"                       other text on the "yes" button;
 *   data-confirm-safe                                not a destructive action: the "yes" button is not red;
 *   <input type="checkbox" data-confirm-check="...">  asks when the box is ticked (deleted on save).
 * alert() shows as an error notice.
 * Strings come from window.OLYMP_UI (templates/base.html).
 */
(function (root) {
    'use strict';

    function strings() {
        return root.OLYMP_UI || {yes: 'Yes', no: 'No', close: 'Close'};
    }

    var open = null;

    // An open modal <dialog> sits in the top layer above everything and makes the rest of the page
    // inert: the window and the notices go inside it then.
    function layer() {
        var doc = root.document;
        var list = doc.querySelectorAll('dialog[open]');
        for (var i = list.length - 1; i >= 0; i--) {
            try {
                if (list[i].matches(':modal')) return list[i];
            } catch (e) {
                return list[i];
            }
        }
        return doc.body;
    }

    function confirmBox(text, opts) {
        opts = opts || {};
        var S = strings();
        if (open) open.finish(false);
        return new Promise(function (resolve) {
            var doc = root.document;
            var last = doc.activeElement;
            var backdrop = doc.createElement('div');
            backdrop.className = 'ui-backdrop';
            var box = doc.createElement('div');
            box.className = 'ui-modal';
            box.setAttribute('role', 'alertdialog');
            box.setAttribute('aria-modal', 'true');
            var msg = doc.createElement('div');
            msg.className = 'ui-modal-text';
            msg.id = 'ui-modal-text';
            msg.textContent = text;
            box.setAttribute('aria-labelledby', msg.id);
            var buttons = doc.createElement('div');
            buttons.className = 'ui-modal-buttons';
            var no = doc.createElement('button');
            no.type = 'button';
            no.className = 'ui-btn ui-no';
            no.textContent = opts.no || S.no;
            var yes = doc.createElement('button');
            yes.type = 'button';
            yes.className = 'ui-btn ui-yes' + (opts.danger === false ? '' : ' ui-danger');
            yes.textContent = opts.yes || S.yes;
            if (!opts.alone) buttons.appendChild(no);
            buttons.appendChild(yes);
            box.appendChild(msg);
            box.appendChild(buttons);
            backdrop.appendChild(box);
            layer().appendChild(backdrop);
            doc.documentElement.classList.add('ui-modal-open');

            var done = false;
            function finish(answer) {
                if (done) return;
                done = true;
                open = null;
                doc.removeEventListener('keydown', onKey, true);
                backdrop.remove();
                if (!doc.querySelector('.ui-backdrop')) doc.documentElement.classList.remove('ui-modal-open');
                if (last && last.focus && doc.contains(last)) {
                    try { last.focus({preventScroll: true}); } catch (e) {}
                }
                resolve(answer);
            }
            function onKey(e) {
                if (e.key === 'Escape') {
                    e.preventDefault();
                    e.stopPropagation();
                    finish(false);
                } else if (e.key === 'Tab') {
                    // Keep the focus inside the window.
                    e.preventDefault();
                    (doc.activeElement === yes && !opts.alone ? no : yes).focus();
                }
            }
            open = {finish: finish};
            no.addEventListener('click', function () { finish(false); });
            yes.addEventListener('click', function () { finish(true); });
            backdrop.addEventListener('mousedown', function (e) {
                if (e.target === backdrop) finish(false);
            });
            doc.addEventListener('keydown', onKey, true);
            // "No" has the focus: Enter by habit does not delete anything.
            (opts.alone ? yes : no).focus();
        });
    }

    /* A field in the site's window, in place of the browser's prompt(). */
    function askBox(text, opts) {
        opts = opts || {};
        var S = strings();
        if (open) open.finish(null);
        return new Promise(function (resolve) {
            var doc = root.document;
            var last = doc.activeElement;
            var backdrop = doc.createElement('div');
            backdrop.className = 'ui-backdrop';
            var box = doc.createElement('form');
            box.className = 'ui-modal ui-ask';
            box.setAttribute('role', 'dialog');
            box.setAttribute('aria-modal', 'true');
            box.noValidate = true;
            if (text) {
                var msg = doc.createElement('div');
                msg.className = 'ui-modal-text';
                msg.id = 'ui-ask-text';
                msg.textContent = text;
                box.setAttribute('aria-labelledby', msg.id);
                box.appendChild(msg);
            }
            var field = doc.createElement(opts.multiline ? 'textarea' : 'input');
            field.className = 'ui-field';
            if (!opts.multiline) field.type = 'text';
            else field.rows = 4;
            field.value = opts.value || '';
            if (opts.placeholder) field.placeholder = opts.placeholder;
            if (opts.max) field.maxLength = opts.max;
            if (opts.readonly) field.readOnly = true;
            if (!text && opts.placeholder) field.setAttribute('aria-label', opts.placeholder);
            box.appendChild(field);
            var buttons = doc.createElement('div');
            buttons.className = 'ui-modal-buttons';
            var no = doc.createElement('button');
            no.type = 'button';
            no.className = 'ui-btn ui-no';
            no.textContent = opts.no || S.cancel || S.no;
            var yes = doc.createElement('button');
            yes.type = 'submit';
            yes.className = 'ui-btn ui-yes';
            yes.textContent = opts.yes || S.ok || S.yes;
            if (!opts.readonly) buttons.appendChild(no);
            buttons.appendChild(yes);
            box.appendChild(buttons);
            backdrop.appendChild(box);
            layer().appendChild(backdrop);
            doc.documentElement.classList.add('ui-modal-open');

            // The phone's keyboard must not cover the field: lift the window above it.
            var vv = root.visualViewport;
            function lift() {
                var hidden = Math.max(0, root.innerHeight - vv.height - vv.offsetTop);
                box.style.marginBottom = hidden ? hidden + 'px' : '';
            }
            if (vv) vv.addEventListener('resize', lift);

            var done = false;
            function finish(answer) {
                if (done) return;
                done = true;
                open = null;
                if (vv) vv.removeEventListener('resize', lift);
                doc.removeEventListener('keydown', onKey, true);
                backdrop.remove();
                if (!doc.querySelector('.ui-backdrop')) doc.documentElement.classList.remove('ui-modal-open');
                if (last && last.focus && doc.contains(last)) {
                    try { last.focus({preventScroll: true}); } catch (e) {}
                }
                resolve(answer);
            }
            function onKey(e) {
                if (e.key === 'Escape') {
                    e.preventDefault();
                    e.stopPropagation();
                    finish(null);
                } else if (e.key === 'Enter' && opts.multiline && (e.ctrlKey || e.metaKey)) {
                    e.preventDefault();
                    finish(field.value);
                }
            }
            open = {finish: finish};
            no.addEventListener('click', function () { finish(null); });
            box.addEventListener('submit', function (e) {
                e.preventDefault();
                finish(opts.readonly ? null : field.value);
            });
            backdrop.addEventListener('mousedown', function (e) {
                if (e.target === backdrop) finish(null);
            });
            doc.addEventListener('keydown', onKey, true);
            field.focus();
            if (field.select && (opts.readonly || opts.value)) field.select();
        });
    }

    var toastHost = null;

    function toast(text, kind) {
        if (!text) return null;
        var doc = root.document;
        kind = kind || 'success';
        var where = layer();
        if (!toastHost || toastHost.parentNode !== where) {
            if (toastHost && !toastHost.childNodes.length) toastHost.remove();
            toastHost = doc.createElement('div');
            toastHost.className = 'ui-toasts';
            toastHost.setAttribute('aria-live', 'polite');
            where.appendChild(toastHost);
        }
        var item = doc.createElement('div');
        item.className = 'ui-toast ui-toast-' + kind;
        item.setAttribute('role', kind === 'error' ? 'alert' : 'status');
        var icon = doc.createElement('i');
        icon.className = 'fa ' + (kind === 'error' ? 'fa-exclamation-circle' : kind === 'info' ? 'fa-info-circle' : 'fa-check-circle');
        icon.setAttribute('aria-hidden', 'true');
        var span = doc.createElement('span');
        span.className = 'ui-toast-text';
        span.textContent = text;
        var close = doc.createElement('button');
        close.type = 'button';
        close.className = 'ui-toast-close';
        close.setAttribute('aria-label', strings().close);
        close.innerHTML = '&times;';
        item.appendChild(icon);
        item.appendChild(span);
        item.appendChild(close);
        toastHost.appendChild(item);
        var timer = null;
        function hide() {
            if (timer) clearTimeout(timer);
            item.classList.add('ui-toast-out');
            setTimeout(function () { item.remove(); }, 250);
        }
        close.addEventListener('click', hide);
        // Errors stay until closed: they usually say what to fix.
        if (kind !== 'error') timer = setTimeout(hide, Math.max(4000, Math.min(10000, text.length * 70)));
        return item;
    }

    /* ---- data-confirm ---- */

    function askFor(el) {
        var text = el.getAttribute('data-confirm');
        return confirmBox(text, {
            yes: el.getAttribute('data-confirm-yes') || undefined,
            danger: !el.hasAttribute('data-confirm-safe'),
        });
    }

    function onSubmit(e) {
        var form = e.target;
        if (!form || form.tagName !== 'FORM') return;
        if (form._uiConfirmed) {
            form._uiConfirmed = false;
            return;
        }
        var submitter = e.submitter || null;
        var source = null;
        if (submitter && submitter.hasAttribute('data-confirm')) source = submitter;
        else if (form.hasAttribute('data-confirm') && !(submitter && submitter.hasAttribute('data-no-confirm'))) source = form;
        if (!source) return;
        var only = form.getAttribute('data-confirm-if');
        if (source === form && only && !form.querySelector(only)) return;
        e.preventDefault();
        e.stopImmediatePropagation();
        askFor(source).then(function (yes) {
            if (!yes) return;
            form._uiConfirmed = true;
            if (form.requestSubmit) {
                try {
                    form.requestSubmit(submitter && submitter.form === form ? submitter : undefined);
                    return;
                } catch (err) {}
            }
            // Old browsers: keep the pressed button's name and value.
            if (submitter && submitter.name) {
                var hidden = root.document.createElement('input');
                hidden.type = 'hidden';
                hidden.name = submitter.name;
                hidden.value = submitter.value;
                form.appendChild(hidden);
            }
            form._uiConfirmed = false;
            form.submit();
        });
    }

    function onClick(e) {
        var el = e.target.closest && e.target.closest('[data-confirm]');
        if (!el || el.tagName === 'FORM') return;
        // Submit buttons are asked about on submit, where the form is known.
        if ((el.tagName === 'BUTTON' && (el.type || 'submit') === 'submit' && el.form) ||
            (el.tagName === 'INPUT' && el.type === 'submit')) return;
        if (el._uiConfirmed) {
            el._uiConfirmed = false;
            return;
        }
        if (el.disabled) return;
        e.preventDefault();
        e.stopImmediatePropagation();
        askFor(el).then(function (yes) {
            if (!yes) return;
            el._uiConfirmed = true;
            el.click();
            el._uiConfirmed = false;
        });
    }

    /* A checkbox with data-confirm (e.g. "delete this card" applied on save) asks when it is ticked. */
    function onChange(e) {
        var box = e.target;
        if (!box || box.type !== 'checkbox' || !box.checked || !box.hasAttribute('data-confirm-check')) return;
        if (box._uiConfirmed) {
            box._uiConfirmed = false;
            return;
        }
        box.checked = false;
        e.stopImmediatePropagation();
        confirmBox(box.getAttribute('data-confirm-check'), {danger: true}).then(function (yes) {
            if (!yes) return;
            box.checked = true;
            box._uiConfirmed = true;
            box.dispatchEvent(new Event('input', {bubbles: true}));
            box.dispatchEvent(new Event('change', {bubbles: true}));
        });
    }

    if (root.document) {
        root.document.addEventListener('submit', onSubmit, true);
        root.document.addEventListener('click', onClick, true);
        root.document.addEventListener('change', onChange, true);
        var start = function () {
            var list = root.OLYMP_UI && root.OLYMP_UI.messages;
            if (list) list.forEach(function (m) { toast(m[0], m[1]); });
        };
        if (root.document.readyState === 'loading') root.document.addEventListener('DOMContentLoaded', start);
        else start();
    }

    // Old-style alert() calls (mostly "could not save" errors) show as a notice instead of
    // the browser's own box.
    var nativeAlert = root.alert;
    root.alert = function (msg) {
        if (!root.document || !root.document.body) return nativeAlert && nativeAlert.call(root, msg);
        toast(msg == null ? '' : String(msg), 'error');
    };

    root.OlympUI = {confirm: confirmBox, toast: toast, ask: askBox};
})(window);
