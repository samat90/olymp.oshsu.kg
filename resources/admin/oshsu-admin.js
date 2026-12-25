/* OshSU Olymp admin: list filters as drop-down lists, section links on long forms. */
document.addEventListener('DOMContentLoaded', function () {
    // "View on site" in lists: an icon with a tooltip, so the table fits.
    document.querySelectorAll('#result_list td.field-show_public a, #result_list td.field-view_on_site a').forEach(function (a) {
        a.title = a.textContent.trim();
        a.setAttribute('aria-label', a.title);
        a.classList.add('oa-site-link');
    });
    // Filters: one row of drop-down lists under the search, instead of a side column.
    var filters = document.getElementById('changelist-filter');
    if (filters) {
        var container = document.querySelector('#changelist .changelist-form-container');
        var toolbar = document.getElementById('toolbar');
        if (toolbar) toolbar.after(filters);
        else if (container) container.prepend(filters);
        filters.querySelectorAll('select[data-oa-filter]').forEach(function (select) {
            select.addEventListener('change', function () {
                window.location.search = select.value;
            });
        });
    }

    // Long forms: links to every section at the top; a closed section opens when its link is used.
    var form = document.querySelector('body.change-form #content-main > form');
    if (!form) return;
    var sections = [];
    form.querySelectorAll('fieldset.module h2')
        .forEach(function (heading) {
            if (heading.closest('.inline-related:not(.tabular)')) return;
            if (!heading.getClientRects().length) return;
            var box = heading.closest('.inline-group') || heading.closest('fieldset');
            var name = heading.textContent.trim();
            if (!name || !box) return;
            if (!box.id) box.id = 'oa-section-' + sections.length;
            sections.push({box: box, name: name, details: heading.closest('details')});
        });
    if (sections.length < 3) return;
    var nav = document.createElement('nav');
    nav.className = 'oa-sections';
    sections.forEach(function (section) {
        var link = document.createElement('a');
        link.href = '#' + section.box.id;
        link.textContent = section.name;
        var count = section.box.querySelectorAll('.inline-related.has_original').length;
        if (count) {
            var badge = document.createElement('span');
            badge.textContent = count;
            link.appendChild(badge);
        }
        link.addEventListener('click', function (event) {
            event.preventDefault();
            if (section.details) section.details.open = true;
            section.box.scrollIntoView({behavior: 'smooth', block: 'start'});
            history.replaceState(null, '', link.href);
        });
        nav.appendChild(link);
    });
    form.before(nav);
});
