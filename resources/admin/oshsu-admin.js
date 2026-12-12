/* The theme shows each list filter as a row that opens on hover: titles and values run over each
   other, and a phone has no hover. Every filter becomes an ordinary drop-down list instead. */
document.addEventListener('DOMContentLoaded', function () {
    document.querySelectorAll('#changelist-filter .filter').forEach(function (filter) {
        var title = filter.querySelector('h3');
        var list = filter.querySelector('ul');
        if (!title || !list) return;
        var label = document.createElement('label');
        var caption = document.createElement('span');
        var select = document.createElement('select');
        caption.textContent = title.textContent.trim();
        list.querySelectorAll('li').forEach(function (item) {
            var link = item.querySelector('a');
            if (!link) return;
            var chosen = item.classList.contains('selected');
            select.add(new Option(link.textContent.trim(), link.getAttribute('href'), chosen, chosen));
        });
        select.addEventListener('change', function () {
            window.location.search = select.value;
        });
        label.appendChild(caption);
        label.appendChild(select);
        filter.replaceChildren(label);
    });
});
