/* Sunrise and sunset in Osh for any date (the NOAA solar equations) and the colours of the sky around them.
 * Everything is counted in UTC milliseconds, so the time zone of the visitor does not matter.
 *
 *     node scripts/dev/test_sun.js
 */
(function (global) {
    'use strict';

    var LATITUDE = 40.5283, LONGITUDE = 72.7985;
    var OFFSET = 6 * 3600000; // Asia/Bishkek: UTC+6 all year round.
    var MINUTE = 60000, DAY = 86400000;
    var RAD = Math.PI / 180;

    // Sunrise and sunset (UTC milliseconds) of the Osh calendar day that contains the moment.
    function sunTimes(moment) {
        var midnight = Math.floor((moment + OFFSET) / DAY) * DAY;
        var noon = midnight + DAY / 2 - OFFSET;
        var century = (noon / DAY + 2440587.5 - 2451545) / 36525;
        var meanLong = (280.46646 + century * (36000.76983 + century * 0.0003032)) % 360;
        var anomaly = (357.52911 + century * (35999.05029 - century * 0.0001537)) * RAD;
        var eccentricity = 0.016708634 - century * (0.000042037 + century * 0.0000001267);
        var center = Math.sin(anomaly) * (1.914602 - century * (0.004817 + century * 0.000014))
            + Math.sin(2 * anomaly) * (0.019993 - century * 0.000101) + Math.sin(3 * anomaly) * 0.000289;
        var node = (125.04 - 1934.136 * century) * RAD;
        var apparent = (meanLong + center - 0.00569 - 0.00478 * Math.sin(node)) * RAD;
        var obliquity = (23 + (26 + (21.448 - century * (46.815 + century * (0.00059 - century * 0.001813))) / 60) / 60
            + 0.00256 * Math.cos(node)) * RAD;
        var declination = Math.asin(Math.sin(obliquity) * Math.sin(apparent));
        var y = Math.pow(Math.tan(obliquity / 2), 2);
        var long2 = 2 * meanLong * RAD;
        var equationOfTime = 4 / RAD * (y * Math.sin(long2) - 2 * eccentricity * Math.sin(anomaly)
            + 4 * eccentricity * y * Math.sin(anomaly) * Math.cos(long2)
            - 0.5 * y * y * Math.sin(2 * long2) - 1.25 * eccentricity * eccentricity * Math.sin(2 * anomaly));
        // 90.833 degrees: the upper edge of the sun on the horizon, with refraction.
        var hourAngle = Math.acos(Math.cos(90.833 * RAD) / (Math.cos(LATITUDE * RAD) * Math.cos(declination))
            - Math.tan(LATITUDE * RAD) * Math.tan(declination)) / RAD;
        var solarNoon = midnight + (720 - 4 * LONGITUDE - equationOfTime) * MINUTE;
        return {rise: solarNoon - 4 * hourAngle * MINUTE, set: solarNoon + 4 * hourAngle * MINUTE};
    }

    // Colours of the gradient: top, middle, bottom.
    var NIGHT = ['#070d1f', '#101c36', '#1e3054'];
    var DAWN = ['#253a63', '#6b5379', '#c0715a'];
    var DUSK = ['#182549', '#50406a', '#a8554a'];
    var NOON = ['#1d4f8c', '#2f6cab', '#4a86bd'];

    function mix(from, to, part) {
        return from.map(function (colour, index) {
            return '#' + [1, 3, 5].map(function (at) {
                var a = parseInt(colour.substr(at, 2), 16);
                var b = parseInt(to[index].substr(at, 2), 16);
                return ('0' + Math.round(a + (b - a) * part).toString(16)).slice(-2);
            }).join('');
        });
    }

    // Keys are [minutes from the sunrise or sunset, colours]; between two keys the sky changes gradually.
    function between(keys, minute) {
        var i = 1;
        while (i < keys.length - 1 && minute > keys[i][0]) i++;
        var from = keys[i - 1], to = keys[i];
        var part = Math.min(Math.max((minute - from[0]) / (to[0] - from[0]), 0), 1);
        return mix(from[1], to[1], part);
    }

    // What the sky shows at the moment: which body, how far along its way (0..1), the colours and the phase.
    function skyAt(moment) {
        var today = sunTimes(moment);
        var day = moment >= today.rise && moment < today.set;
        var start = today.rise, end = today.set;
        if (!day) {
            start = moment < today.rise ? sunTimes(moment - DAY).set : today.set;
            end = moment < today.rise ? today.rise : sunTimes(moment + DAY).rise;
        }
        var fromRise = (moment - today.rise) / MINUTE;
        var fromSet = (moment - today.set) / MINUTE;
        var morning = moment < (today.rise + today.set) / 2;
        var colours = morning
            ? between([[-40, NIGHT], [0, DAWN], [60, NOON]], fromRise)
            : between([[-60, NOON], [0, DUSK], [40, NIGHT]], fromSet);
        var phase = day ? 'day' : 'night';
        if (morning && fromRise > -40 && fromRise < 40) phase = 'dawn';
        if (!morning && fromSet > -45 && fromSet < 30) phase = 'dusk';
        return {body: day ? 'sun' : 'moon', part: (moment - start) / (end - start), phase: phase, colours: colours};
    }

    var api = {sunTimes: sunTimes, skyAt: skyAt};
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    else global.OshSky = api;
})(typeof window !== 'undefined' ? window : this);
