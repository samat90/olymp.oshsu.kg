// Submission activity on the profile page: a GitHub-like grid, one column per week, Monday on top.
function init_submission_table($, submission_activity, metadata, language_code) {
    language_code = date_locale(language_code);
    var activity_levels = 5;
    var current_year = new Date().getFullYear();
    var $div = $('#submission-activity');
    var $grid = $div.find('#submission-activity-grid');
    var $scroll = $div.find('.sa-scroll');
    var $box = $div.find('.sa-box');
    var $tip = $div.find('.sa-tip');

    function isodate(day) {
        var m = day.getMonth() + 1, d = day.getDate();
        return day.getFullYear() + '-' + (m < 10 ? '0' : '') + m + '-' + (d < 10 ? '0' : '') + d;
    }

    function show_tip(cell) {
        var c = cell.getBoundingClientRect(), b = $box[0].getBoundingClientRect();
        $tip.text(cell.getAttribute('data-submission-activity')).prop('hidden', false);
        var w = $tip.outerWidth();
        var left = Math.max(4, Math.min(c.left - b.left + c.width / 2 - w / 2, b.width - w - 4));
        $tip.css({left: left, top: c.top - b.top - $tip.outerHeight() - 6});
    }

    function draw_contribution(year) {
        $grid.empty();
        $tip.prop('hidden', true);
        $div.find('#year').attr('data-year', year);
        $div.find('#prev-year-action').css('visibility', year > (metadata.min_year || current_year) ? '' : 'hidden');
        $div.find('#next-year-action').css('visibility', year < current_year ? '' : 'hidden');

        var start_day = new Date(year, 0, 1);
        var end_day = new Date(year + 1, 0, 0);
        if (year == current_year) {
            end_day = new Date();
            start_day = new Date(end_day.getFullYear() - 1, end_day.getMonth(), end_day.getDate() + 1);
            $div.find('#year').text('');
        } else {
            $div.find('#year').text(year);
        }
        var days = [];
        for (var day = new Date(start_day); day <= end_day; day.setDate(day.getDate() + 1)) {
            days.push({date: new Date(day), row: (day.getDay() + 6) % 7, activity: submission_activity[isodate(day)] || 0});
        }

        var sum_activity = days.reduce(function (sum, obj) { return sum + obj.activity; }, 0);
        $div.find('#submission-total-count').text(
            ngettext('%(cnt)d total submission', '%(cnt)d total submissions', sum_activity)
                .replace('%(cnt)d', sum_activity)
        );
        $('#submission-activity-header').text(year == current_year
            ? ngettext('%(cnt)d submission in the last year', '%(cnt)d submissions in the last year', sum_activity)
                .replace('%(cnt)d', sum_activity)
            : ngettext('%(cnt)d submission in %(year)d', '%(cnt)d submissions in %(year)d', sum_activity)
                .replace('%(cnt)d', sum_activity).replace('%(year)d', year));

        var offset = days[0].row;
        var weeks = Math.ceil((days.length + offset) / 7);
        $grid.css('grid-template-columns', 'repeat(' + weeks + ', minmax(10px, 1fr))');
        var max_activity = Math.max(1, Math.max.apply(null, days.map(function (obj) { return obj.activity; })));
        var cells = [], last_month_col = -3;
        days.forEach(function (obj, i) {
            var col = Math.floor((i + offset) / 7) + 1;
            if (obj.date.getDate() === 1 && col - last_month_col >= 3 && col <= weeks - 2) {
                last_month_col = col;
                cells.push($('<span class="sa-month">').css('grid-column', col + ' / span 3')
                    .text(obj.date.toLocaleDateString(language_code, {month: 'short'}).replace('.', '')));
            }
            var level = Math.ceil((obj.activity / max_activity) * (activity_levels - 1));
            var text = ngettext('%(cnt)d submission on %(date)s', '%(cnt)d submissions on %(date)s', obj.activity)
                .replace('%(cnt)d', obj.activity)
                .replace('%(date)s', obj.date.toLocaleDateString(language_code, {month: 'short', year: 'numeric', day: 'numeric'}));
            cells.push($('<span class="activity-label activity-' + level + '">')
                .css({'grid-column': col, 'grid-row': obj.row + 2})
                .attr('data-submission-activity', text));
        });
        $grid.append(cells);
        $scroll.scrollLeft($scroll[0].scrollWidth);
    }

    $grid.on('mouseenter click', '.activity-label', function () { show_tip(this); });
    $grid.on('mouseleave', function () { $tip.prop('hidden', true); });
    $scroll.on('scroll', function () { $tip.prop('hidden', true); });

    $('#prev-year-action').click(function () {
        draw_contribution(parseInt($div.find('#year').attr('data-year')) - 1);
    });
    $('#next-year-action').click(function () {
        draw_contribution(parseInt($div.find('#year').attr('data-year')) + 1);
    });

    $div.css('display', '');
    draw_contribution(current_year);
}

window.init_submission_table = init_submission_table;
