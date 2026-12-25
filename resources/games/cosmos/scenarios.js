/* «Код Вселенной»: the list of scenarios played in the theatre. A module of sims/ is loaded only when its scenario
 * starts. truth: 'model' (a model on real physics), 'hypothesis' (one of the ways it may go or may have gone),
 * 'based' (a model of a real observed event).
 */
export const SIMS = [
    {id: 'galaxies', truth: 'hypothesis', ru: 'Андромеда и Млечный Путь', ky: 'Андромеда жана Саманчынын жолу'},
    {id: 'blackhole', truth: 'model', ru: 'Чёрная дыра', ky: 'Кара тешик'},
    {id: 'tde', truth: 'model', ru: 'Звезда у чёрной дыры', ky: 'Кара тешиктин жанындагы жылдыз'},
    {id: 'merger', truth: 'based', ru: 'Слияние чёрных дыр', ky: 'Кара тешиктердин кошулушу'},
    {id: 'supernova', truth: 'model', ru: 'Сверхновая', ky: 'Супержаңы жылдыз'},
    {id: 'sunfuture', truth: 'model', ru: 'Будущее Солнца', ky: 'Күндүн келечеги'},
    {id: 'birth', truth: 'model', ru: 'Рождение Солнечной системы', ky: 'Күн системасынын жаралышы'},
    {id: 'moon', truth: 'hypothesis', ru: 'Рождение Луны', ky: 'Айдын жаралышы'},
    {id: 'impact', truth: 'model', ru: 'Падение астероида', ky: 'Астероиддин кулашы'},
    {id: 'bigbang', truth: 'model', ru: 'Расширение Вселенной', ky: 'Ааламдын кеңейиши'}
];
