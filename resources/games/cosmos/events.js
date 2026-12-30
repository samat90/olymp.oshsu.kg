/* «Код Вселенной»: real events of the sky. Each one is found by Astronomy Engine after the model's date, the clock is
 * set a little before it and runs, the camera takes a place to watch from, and a caption says what happens.
 */
import * as THREE from 'three';

const KM_AU = 149597870.7;
const OSH = {lat: 40.53, lon: 72.8, height: 1000};

export const EVENTS = [
    {id: 'solar', ru: 'Солнечное затмение', ky: 'Күндүн тутулушу'},
    {id: 'osh', ru: 'Затмение в Оше', ky: 'Оштогу тутулуу'},
    {id: 'lunar', ru: 'Лунное затмение', ky: 'Айдын тутулушу'},
    {id: 'full', ru: 'Полнолуние', ky: 'Толгон ай'},
    {id: 'super', ru: 'Суперлуние', ky: 'Супер ай'},
    {id: 'mars', ru: 'Противостояние Марса', ky: 'Марстын каршы туруусу'},
    {id: 'jupiter', ru: 'Противостояние Юпитера', ky: 'Юпитердин каршы туруусу'},
    {id: 'saturn', ru: 'Противостояние Сатурна', ky: 'Сатурндун каршы туруусу'},
    {id: 'conjunction', ru: 'Великое соединение', ky: 'Улуу жакындашуу'},
    {id: 'mercury', ru: 'Прохождение Меркурия', ky: 'Меркурийдин өтүшү'},
    {id: 'venus', ru: 'Прохождение Венеры', ky: 'Венеранын өтүшү'},
    {id: 'equinox', ru: 'Равноденствие', ky: 'Күн-түн теңелүү'},
    {id: 'solstice', ru: 'Солнцестояние', ky: 'Күндүн туруусу'}
];

const MONTHS = {
    ru: ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября',
         'декабря'],
    ky: ['январь', 'февраль', 'март', 'апрель', 'май', 'июнь', 'июль', 'август', 'сентябрь', 'октябрь', 'ноябрь',
         'декабрь']
};

function pad(n) { return (n < 10 ? '0' : '') + n; }

/** "6 февраля 2027, 21:59" / "6-февраль 2027, 21:59" in Osh time (UTC+6). */
export function dateText(ms, lang, withTime) {
    const d = new Date(ms + 6 * 3600000);
    const day = d.getUTCDate(), month = MONTHS[lang][d.getUTCMonth()], year = d.getUTCFullYear();
    const time = withTime === false ? '' : ', ' + pad(d.getUTCHours()) + ':' + pad(d.getUTCMinutes());
    return (lang === 'ky' ? day + '-' + month : day + ' ' + month) + ' ' + year + time;
}

function num(v, digits) { return window.Cosmos.core.num(v, digits); }

function duration(minutes, lang) {
    const h = Math.floor(minutes / 60), m = Math.round(minutes - h * 60);
    if (lang === 'ky') return (h ? h + ' саат ' : '') + m + ' мүнөт';
    return (h ? h + ' ч ' : '') + m + ' мин';
}

function place(lat, lon, lang) {
    const la = Math.round(Math.abs(lat)), lo = Math.round(Math.abs(lon));
    if (lang === 'ky') {
        return (lat >= 0 ? 'түндүк' : 'түштүк') + ' кеңдиктин ' + la + '°, ' + (lon >= 0 ? 'чыгыш' : 'батыш') +
            ' узундуктун ' + lo + '°';
    }
    return la + '° ' + (lat >= 0 ? 'с. ш.' : 'ю. ш.') + ', ' + lo + '° ' + (lon >= 0 ? 'в. д.' : 'з. д.');
}

/** An equatorial vector of Astronomy → scene axes. */
function sceneOf(v) { return new THREE.Vector3(v.x, v.z, -v.y); }

const ECLIPTIC_NORTH = new THREE.Vector3(0, Math.cos(23.4393 * Math.PI / 180), Math.sin(23.4393 * Math.PI / 180));

/** Looks at the Earth from the Sun's side, a little aside: the Moon's shadow on the day side. */
function sunSide(A, when, aside) {
    const sun = sceneOf(A.GeoVector('Sun', A.MakeTime(when), true)).normalize();
    const side = new THREE.Vector3(0, 1, 0).cross(sun).normalize();
    return sun.multiplyScalar(0.92).addScaledVector(side, aside === undefined ? 0.38 : aside);
}

const ECLIPSE_KIND = {
    ru: {total: 'Полное', annular: 'Кольцеобразное', partial: 'Частное', hybrid: 'Гибридное'},
    ky: {total: 'Толук', annular: 'Шакек сымал', partial: 'Жарым-жартылай', hybrid: 'Аралаш'}
};

/**
 * Finds the event after `from` (ms) → {title, text, at (ms, the clock), rate (model s per s), focus (object name),
 * log, dir (Vector3 or null), fov, markers (false: no glow markers on planets)}; null when there is none.
 */
export function findEvent(A, id, from, lang) {
    const T = (ms) => A.MakeTime(new Date(ms));
    const start = T(Math.min(Math.max(from, Date.UTC(-2990, 0, 1)), Date.UTC(2990, 0, 1)) + 3600000);
    const ru = lang !== 'ky';
    const title = (EVENTS.find((e) => e.id === id) || {})[lang] || '';
    let ev;
    switch (id) {
    case 'solar': {
        ev = A.SearchGlobalSolarEclipse(start);
        const at = ev.peak.date.getTime();
        const kind = ECLIPSE_KIND[lang][ev.kind] || '';
        let text = ru ? kind + ' солнечное затмение ' + dateText(at, lang) + '. '
            : dateText(at, lang) + ': Күндүн ' + kind.toLowerCase() + ' тутулушу. ';
        if (ev.kind === 'partial') {
            text += ru ? 'Тень Луны проходит мимо Земли, на неё падает только полутень.'
                : 'Айдын көлөкөсү Жерге тийбей өтөт, Жерге анын жарым көлөкөсү гана түшөт.';
        } else {
            text += ru ? 'В середине затмения тень Луны в точке ' + place(ev.latitude, ev.longitude, lang)
                : 'Тутулуунун ортосунда Айдын көлөкөсү ' + place(ev.latitude, ev.longitude, lang) + ' чекитинде.';
            if (ev.kind === 'annular') {
                text += ru ? ' Луна далеко от Земли и не закрывает Солнце целиком: остаётся огненное кольцо.'
                    : ' Ай Жерден алыс болгондуктан Күндү толук жаппайт: оттуу шакек калат.';
            }
        }
        return {title, text, at: at - 30 * 60000, rate: 60, focus: 'Earth', log: 7.75, dir: sunSide(A, ev.peak.date)};
    }
    case 'osh': {
        const observer = new A.Observer(OSH.lat, OSH.lon, OSH.height);
        ev = A.SearchLocalSolarEclipse(start, observer);
        for (let i = 0; i < 60 && ev.obscuration < 0.2; i++) ev = A.NextLocalSolarEclipse(ev.peak.time, observer);
        if (ev.obscuration < 0.2) return null;
        const at = ev.peak.time.date.getTime();
        const pct = Math.round(ev.obscuration * 100);
        const text = ru ? 'Солнечное затмение в Оше ' + dateText(at, lang) + ': Луна закроет ' + pct +
            '% диска Солнца. Тень Луны проходит по Центральной Азии.'
            : dateText(at, lang) + ' Ошто Күн тутулат: Ай Күндүн бетинин ' + pct +
            '% жабат. Айдын көлөкөсү Борбордук Азияны басып өтөт.';
        return {title, text, at: at - 30 * 60000, rate: 60, focus: 'Earth', log: 7.75,
                dir: sunSide(A, ev.peak.time.date, 0.2)};
    }
    case 'lunar': {
        ev = A.SearchLunarEclipse(start);
        for (let i = 0; i < 12 && ev.kind === 'penumbral'; i++) ev = A.NextLunarEclipse(ev.peak);
        const at = ev.peak.date.getTime();
        let text;
        if (ev.kind === 'total') {
            text = ru ? 'Полное лунное затмение ' + dateText(at, lang) + '. Луна ' + duration(ev.sd_total * 2, lang) +
                ' в тени Земли и краснеет: на неё попадает только свет, прошедший через атмосферу Земли.'
                : dateText(at, lang) + ': Айдын толук тутулушу. Ай ' + duration(ev.sd_total * 2, lang) +
                ' Жердин көлөкөсүндө турат жана кызарат: ага Жердин абасынан өткөн жарык гана жетет.';
        } else {
            text = ru ? 'Частное лунное затмение ' + dateText(at, lang) + ': тень Земли закрывает часть Луны.'
                : dateText(at, lang) + ': Айдын жарым-жартылай тутулушу. Жердин көлөкөсү Айдын бир бөлүгүн жабат.';
        }
        const sun = sceneOf(A.GeoVector('Sun', ev.peak, true)).normalize();
        const side = new THREE.Vector3(0, 1, 0).cross(sun).normalize();
        const dir = sun.clone().multiplyScalar(0.2).addScaledVector(side, 0.98);
        return {title, text, at: at - (ev.sd_partial + 8) * 60000, rate: 300, focus: 'Moon', log: 7.15, dir};
    }
    case 'full':
    case 'super': {
        let t = start, d = 0;
        for (let i = 0; i < 40; i++) {
            ev = A.SearchMoonPhase(180, t, 40);
            d = A.GeoMoon(ev).Length() * KM_AU;
            if (id === 'full' || d < 361900) break;
            t = ev.AddDays(1);
        }
        const at = ev.date.getTime();
        const km = num(Math.round(d / 100) * 100);
        let text;
        if (id === 'full') {
            text = ru ? 'Полнолуние ' + dateText(at, lang) + '. Луна напротив Солнца, и с Земли видна вся её ' +
                'освещённая сторона. До Луны ' + km + ' км.'
                : dateText(at, lang) + ': толгон ай. Ай Күндүн каршысында, Жерден анын жарык бети толугу менен ' +
                'көрүнөт. Айга чейин ' + km + ' км.';
        } else {
            text = ru ? 'Суперлуние ' + dateText(at, lang) + ': полнолуние, когда Луна ближе всего к Земле — ' + km +
                ' км. Она кажется больше и ярче обычного полнолуния.'
                : dateText(at, lang) + ': супер ай. Толгон ай Жерге эң жакын келет — ' + km +
                ' км. Ал кадимки толгон айдан чоңураак жана жарыгыраак көрүнөт.';
        }
        // From the Earth's side, a little aside of the line Sun–Moon (out of the Earth's shadow): the whole lit face.
        const sun = sceneOf(A.GeoVector('Sun', ev, true)).normalize();
        const side = new THREE.Vector3(0, 1, 0).cross(sun).normalize();
        const dir = sun.clone().multiplyScalar(0.94).addScaledVector(side, 0.34);
        return {title, text, at: at - 6 * 3600000, rate: 3600, focus: 'Moon', log: 7.2, dir};
    }
    case 'mars':
    case 'jupiter':
    case 'saturn': {
        const body = {mars: 'Mars', jupiter: 'Jupiter', saturn: 'Saturn'}[id];
        ev = A.SearchRelativeLongitude(body, 0, start);
        const at = ev.date.getTime();
        const mkm = num(A.GeoVector(body, ev, true).Length() * KM_AU / 1e6, 0);
        const words = {
            mars: [' Всю ночь Марс виден яркой красной точкой.', ' Марс түнү бою ачык кызыл чекит болуп көрүнөт.'],
            jupiter: [' В бинокль видны четыре его больших спутника.', ' Дүрбү менен анын төрт чоң жандоочусу көрүнөт.'],
            saturn: [' Лучшее время рассмотреть кольца в телескоп.', ' Шакектерин телескоп менен көрүүгө эң ыңгайлуу убак.']
        }[id];
        const name = {mars: ['Марс', 'Марсты'], jupiter: ['Юпитер', 'Юпитерди'], saturn: ['Сатурн', 'Сатурнду']}[id];
        const text = ru ? title + ' ' + dateText(at, lang, false) + ': Земля обгоняет ' + name[0] +
            ' по орбите, и он напротив Солнца. До него ' + mkm + ' млн км.' + words[0]
            : dateText(at, lang, false) + ': Жер ' + name[1] + ' орбитада басып өтөт, ал Күндүн каршысында. Ага ' +
            'чейин ' + mkm + ' млн км.' + words[1];
        const helio = sceneOf(A.HelioVector(body, ev)).normalize();
        const dir = ECLIPTIC_NORTH.clone().multiplyScalar(0.8).addScaledVector(helio, 0.6);
        const log = {mars: 11.3, jupiter: 12.05, saturn: 12.35}[id];
        return {title, text, at: at - 20 * 86400000, rate: 86400, focus: body, log, dir};
    }
    case 'conjunction': {
        // The closest approach of Jupiter and Saturn on the sky within 30 years: a scan by days, then by hours.
        let best = 99, bestT = null;
        const angle = (t) => A.AngleBetween(A.GeoVector('Jupiter', t, true), A.GeoVector('Saturn', t, true));
        const t0 = start.date.getTime();
        for (let d = 0; d < 30 * 365; d += 2) {
            const t = T(t0 + d * 86400000), a = angle(t);
            if (a < best) { best = a; bestT = t0 + d * 86400000; }
        }
        for (let h = -48; h <= 48; h++) {
            const ms = bestT + h * 3600000, a = angle(T(ms));
            if (a < best) { best = a; bestT = ms; }
        }
        const deg = num(best, 1);
        const text = ru ? 'Великое соединение ' + dateText(bestT, lang, false) + ': Юпитер и Сатурн сходятся на небе ' +
            'до ' + deg + '°. Так близко они видны примерно раз в 20 лет.'
            : dateText(bestT, lang, false) + ': Юпитер менен Сатурн асманда ' + deg +
            '° чейин жакындашат. Мындай болжол менен 20 жылда бир болот.';
        const t = T(bestT);
        const earth = sceneOf(A.HelioVector('Earth', t));
        const jup = sceneOf(A.HelioVector('Jupiter', t));
        const dir = earth.clone().sub(jup);
        const log = Math.log10(dir.length() * KM_AU * 1000 - 3e7);
        return {title, text, at: bestT - 15 * 86400000, rate: 86400, focus: 'Jupiter', log, dir: dir.normalize(),
                fov: 4};
    }
    case 'mercury':
    case 'venus': {
        const body = id === 'mercury' ? 'Mercury' : 'Venus';
        ev = A.SearchTransit(body, start);
        const at = ev.peak.date.getTime();
        const minutes = (ev.finish.date - ev.start.date) / 60000;
        const text = id === 'mercury'
            ? (ru ? 'Прохождение Меркурия по диску Солнца ' + dateText(at, lang, false) + '. Маленькая чёрная точка ' +
                'идёт по Солнцу ' + duration(minutes, lang) + '. Смотреть на Солнце можно только через солнечный фильтр.'
                : dateText(at, lang, false) + ' Меркурий Күндүн бетинен өтөт. Кичинекей кара чекит Күндүн үстүнөн ' +
                duration(minutes, lang) + ' жылат. Күнгө атайын чыпка аркылуу гана кароого болот.')
            : (ru ? 'Прохождение Венеры по диску Солнца ' + dateText(at, lang, false) + '. Венера идёт по Солнцу ' +
                duration(minutes, lang) + '. Это редкость: прохождения бывают парами раз в сто с лишним лет.'
                : dateText(at, lang, false) + ' Венера Күндүн бетинен ' + duration(minutes, lang) +
                ' өтөт. Бул сейрек болот: мындай өтүүлөр жүз жылдан ашык убакта бир жуп болуп кайталанат.');
        const earth = sceneOf(A.HelioVector('Earth', ev.peak));
        const planet = sceneOf(A.HelioVector(body, ev.peak));
        const dir = earth.clone().sub(planet);
        const log = Math.log10(dir.length() * KM_AU * 1000 - 1e8);
        return {title, text, at: ev.start.date.getTime() - 20 * 60000, rate: id === 'mercury' ? 600 : 900,
                focus: body, log, dir: dir.normalize(), fov: id === 'mercury' ? 0.45 : 0.75, markers: false};
    }
    case 'equinox':
    case 'solstice': {
        let year = start.date.getUTCFullYear(), at = null, which = null;
        for (let i = 0; i < 3 && at === null; i++, year++) {
            const s = A.Seasons(year);
            const list = id === 'equinox' ? [['mar', s.mar_equinox], ['sep', s.sep_equinox]]
                : [['jun', s.jun_solstice], ['dec', s.dec_solstice]];
            for (const [k, v] of list) {
                if (v.date.getTime() > start.date.getTime()) { at = v.date.getTime(); which = k; break; }
            }
        }
        const words = {
            mar: ['Весеннее равноденствие', 'Жазгы күн-түн теңелүү'],
            sep: ['Осеннее равноденствие', 'Күзгү күн-түн теңелүү'],
            jun: ['Летнее солнцестояние', 'Жайкы күн туруу'],
            dec: ['Зимнее солнцестояние', 'Кышкы күн туруу']
        }[which];
        let text;
        if (id === 'equinox') {
            text = ru ? words[0] + ' ' + dateText(at, lang) + '. Солнце над экватором, граница дня и ночи проходит ' +
                'через оба полюса: день и ночь на всей Земле почти по 12 часов.'
                : dateText(at, lang) + ': ' + words[1].toLowerCase() + '. Күн экватордун үстүндө, күн менен түндүн ' +
                'чеги эки уюлдан тең өтөт: бүт Жерде күн менен түн 12 сааттан болот.';
        } else if (which === 'jun') {
            text = ru ? words[0] + ' ' + dateText(at, lang) + '. Северное полушарие сильнее всего наклонено к Солнцу: ' +
                'в Оше самый длинный день, около 15 часов, а за Северным полярным кругом Солнце не заходит.'
                : dateText(at, lang) + ': ' + words[1].toLowerCase() + '. Түндүк жарым шар Күнгө эң көп ыкталат: ' +
                'Ошто эң узун күн, 15 саатка жакын, ал эми Түндүк уюл тегерегинен ары Күн батпайт.';
        } else {
            text = ru ? words[0] + ' ' + dateText(at, lang) + '. Северное полушарие наклонено от Солнца: в Оше ' +
                'самый короткий день, около 9 часов, а за Северным полярным кругом полярная ночь.'
                : dateText(at, lang) + ': ' + words[1].toLowerCase() + '. Түндүк жарым шар Күндөн ыкталат: Ошто ' +
                'эң кыска күн, 9 саатка жакын, ал эми Түндүк уюл тегерегинен ары уюл түнү.';
        }
        const sun = sceneOf(A.GeoVector('Sun', T(at), true)).normalize();
        const q = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), 1.25);
        const dir = sun.applyQuaternion(q).add(new THREE.Vector3(0, 0.25, 0)).normalize();
        return {title, text, at: at - 2 * 3600000, rate: 3600, focus: 'Earth', log: 7.6, dir};
    }
    default:
        return null;
    }
}
