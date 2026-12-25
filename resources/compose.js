/* Compact comment boxes: one or two lines that grow with the text, with the send button shown on focus.
 * Used by the Markdown editor of comments and tickets and by plain textareas marked data-autogrow. */
(function () {
    var text = window.OLYMP_COMPOSE || {send: 'Send', placeholder: ''};
    var MARTOR_FORMS = 'form.comment-submit-form, .ticket-message.new-message form';
    var open = [];

    function value(box) {
        var area = box.querySelector('textarea[data-autogrow], textarea.martor');
        return area ? area.value.trim() : '';
    }

    function show(box) {
        box.classList.add('cc-open');
        if (open.indexOf(box) < 0) open.push(box);
    }

    function closeOthers(target) {
        open = open.filter(function (box) {
            if (!document.contains(box)) return false;
            if (box.contains(target) || value(box)) return true;
            // The editor's own pop-ups (guide, emoji) live outside the form.
            if (target.closest && target.closest('.ui.modal, .ui.dimmer, .ace_autocomplete')) return true;
            box.classList.remove('cc-open');
            return false;
        });
    }

    function grow(area) {
        area.style.height = 'auto';
        var border = area.offsetHeight - area.clientHeight;
        area.style.height = (area.scrollHeight + border) + 'px';
    }

    function setupMartor(form) {
        var holder = form.querySelector('.martor-field');
        var section = form.querySelector('.section-martor');
        if (!holder || !section || !window.ace || holder.ccEditor || !holder.classList.contains('ace_editor')) return;
        var editor = window.ace.edit(holder);
        holder.ccEditor = editor;
        form.classList.add('cc');

        editor.renderer.setShowGutter(false);
        editor.setHighlightActiveLine(false);
        editor.renderer.setScrollMargin(10, 10);
        editor.setOptions({minLines: 2, maxLines: 16, fontSize: 14});

        var hint = form.closest('.ticket-message') ? '' : text.placeholder;
        var placeholder = document.createElement('span');
        placeholder.className = 'cc-placeholder';
        placeholder.textContent = hint;
        editor.container.appendChild(placeholder);

        var send = null;
        if (form.classList.contains('comment-submit-form')) {
            var bar = section.querySelector('.cc-bar');
            if (bar) section.removeChild(bar);
            bar = document.createElement('div');
            bar.className = 'cc-bar';
            send = document.createElement('button');
            send.type = 'submit';
            send.className = 'cc-send';
            send.textContent = text.send;
            bar.appendChild(send);
            section.appendChild(bar);
        }

        function sync() {
            var empty = !editor.getValue().trim();
            placeholder.hidden = editor.getValue() !== '';
            if (send) send.disabled = empty;
            if (!empty) show(form);
        }

        editor.on('change', sync);
        editor.on('focus', function () { show(form); editor.resize(true); });
        sync();
        editor.resize();
    }

    function setup(root) {
        var scope = root && root.querySelectorAll ? root : document;
        Array.prototype.forEach.call(scope.querySelectorAll(MARTOR_FORMS), setupMartor);
        Array.prototype.forEach.call(scope.querySelectorAll('textarea[data-autogrow]'), function (area) {
            if (area.ccReady) return;
            area.ccReady = true;
            var form = area.closest('form');
            if (form) {
                form.classList.add('cc-plain');
                if (area.value.trim()) show(form);
            }
            if (area.value) grow(area);
        });
    }

    document.addEventListener('input', function (event) {
        if (event.target.matches && event.target.matches('textarea[data-autogrow]')) grow(event.target);
    });
    document.addEventListener('focusin', function (event) {
        closeOthers(event.target);
        if (event.target.matches && event.target.matches('textarea[data-autogrow]')) {
            var form = event.target.closest('form');
            if (form) show(form);
        }
    });
    document.addEventListener('mousedown', function (event) { closeOthers(event.target); });

    window.olympCompose = function (root) { setup(root && root.jquery ? root[0] : root); };
    // After the editors of the page are built (their ready handlers are registered earlier).
    if (window.jQuery) window.jQuery(function () { setup(document); });
    else document.addEventListener('DOMContentLoaded', function () { setup(document); });
})();
