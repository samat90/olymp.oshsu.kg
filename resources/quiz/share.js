/* «Поделиться» of a game: on a phone the phone's own menu (copy the link, WhatsApp, Instagram...), on a computer
 * a window with the link and «Копировать».
 *
 *     QuizShare.share({title, text, url}) -> Promise<'shared' | 'cancelled' | 'dialog'>
 *
 * Tests: node scripts/dev/test_quiz_share.js
 */
(function (root) {
    'use strict';

    function L(text) { return root.QZ_L ? root.QZ_L(text) : text; }

    function isPhone() {
        return !!(root.matchMedia && root.matchMedia('(pointer: coarse)').matches);
    }

    // A computer browser may have navigator.share too (Windows, macOS), but its menu there is clumsy:
    // the window with the link is quicker.
    function canNative(data) {
        var nav = root.navigator;
        if (!nav || typeof nav.share !== 'function' || !isPhone()) return false;
        try {
            return !nav.canShare || nav.canShare(data);
        } catch (e) {
            return false;
        }
    }

    function el(tag, cls, props) {
        var node = root.document.createElement(tag);
        if (cls) node.className = cls;
        for (var key in props || {}) if (props.hasOwnProperty(key)) node.setAttribute(key, props[key]);
        return node;
    }

    function copy(input, button) {
        var done = function () {
            button.textContent = L('Скопировано');
            clearTimeout(button.qzTimer);
            button.qzTimer = setTimeout(function () { button.textContent = L('Копировать'); }, 1500);
        };
        var old = function () {
            try {
                if (root.document.execCommand('copy')) done();
            } catch (e) { /* the link stays selected: Ctrl+C */ }
        };
        input.focus();
        input.select();
        var clip = root.navigator && root.navigator.clipboard;
        if (clip && clip.writeText && root.isSecureContext !== false) clip.writeText(input.value).then(done, old);
        else old();
    }

    var box = null;

    function build() {
        box = el('dialog', 'qz-share', {'aria-label': L('Поделиться')});
        var inner = el('div', 'qz-share-in');
        var head = el('div', 'qz-share-head');
        var title = el('b');
        title.textContent = L('Поделиться');
        var close = el('button', 'qz-icon-btn qz-share-x', {type: 'button', 'aria-label': L('Закрыть')});
        close.appendChild(el('i', 'fa fa-times'));
        head.appendChild(title);
        head.appendChild(close);
        var row = el('div', 'qz-share-row');
        var input = el('input', 'qz-input qz-share-link', {type: 'text', readonly: 'readonly', 'aria-label': L('Ссылка')});
        var button = el('button', 'qz-btn qz-btn-primary qz-share-copy', {type: 'button'});
        button.textContent = L('Копировать');
        row.appendChild(input);
        row.appendChild(button);
        inner.appendChild(head);
        inner.appendChild(row);
        box.appendChild(inner);
        close.addEventListener('click', hide);
        button.addEventListener('click', function () { copy(input, button); });
        input.addEventListener('focus', function () { input.select(); });
        // A click on the dark backdrop around the window lands on the dialog itself.
        box.addEventListener('click', function (e) { if (e.target === box) hide(); });
        root.document.body.appendChild(box);
    }

    function hide() {
        if (!box) return;
        if (box.close) box.close();
        else box.removeAttribute('open');
    }

    function dialog(url) {
        if (!box) build();
        var input = box.querySelector('.qz-share-link');
        input.value = url;
        var button = box.querySelector('.qz-share-copy');
        button.textContent = L('Копировать');
        if (!box.open) {
            if (box.showModal) box.showModal();
            else box.setAttribute('open', '');
        }
        input.select();
        return box;
    }

    function share(data) {
        if (canNative(data)) {
            return root.navigator.share(data).then(function () { return 'shared'; }, function (e) {
                if (e && e.name === 'AbortError') return 'cancelled';
                dialog(data.url);
                return 'dialog';
            });
        }
        dialog(data.url);
        return Promise.resolve('dialog');
    }

    var api = {share: share, dialog: dialog, hide: hide, isPhone: isPhone};
    root.QuizShare = api;
    if (typeof module === 'object' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : globalThis);
