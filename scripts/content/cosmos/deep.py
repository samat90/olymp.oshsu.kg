"""Curated deep-sky lists: globular clusters, nebulae, Local Group, superclusters, moons.

Positions are published values (galactic l, b and distance, or J2000 RA/Dec and distance) typed as numbers.
"""
import math

from sources import dump_json, rnd

LY_PER_KPC = 3261.5638
SUN_X = -26000.0
SUN_Z = 65.0

# Globular clusters (Harris 1996, 2010 edition): name, ru, l, b, R_sun kpc.
GLOBULARS = [
    ('Omega Centauri', 'Омега Центавра', 309.10, 14.97, 5.2),
    ('47 Tucanae', '47 Тукана', 305.89, -44.89, 4.5),
    ('M4', None, 350.97, 15.97, 2.2),
    ('M13', None, 59.01, 40.91, 7.1),
    ('M22', None, 9.89, -7.55, 3.2),
    ('M5', None, 3.86, 46.80, 7.5),
    ('M3', None, 42.22, 78.71, 10.2),
    ('M15', None, 65.01, -27.31, 10.4),
    ('M92', None, 68.34, 34.86, 8.3),
    ('M2', None, 53.37, -35.77, 11.5),
    ('M10', None, 15.14, 23.08, 4.4),
    ('M12', None, 15.72, 26.31, 4.8),
    ('M80', None, 352.67, 19.46, 10.0),
    ('M62', None, 353.57, 7.32, 6.8),
    ('M19', None, 356.87, 9.38, 8.8),
    ('M9', None, 5.54, 10.70, 7.9),
    ('M14', None, 21.32, 14.81, 9.3),
    ('M28', None, 7.80, -5.58, 5.5),
    ('M54', None, 5.61, -14.09, 26.5),
    ('M55', None, 8.79, -23.02, 5.4),
    ('M56', None, 62.66, 8.34, 10.4),
    ('M69', None, 1.01, -10.08, 8.2),
    ('M70', None, 2.85, -12.51, 9.0),
    ('M71', None, 56.75, -4.56, 4.0),
    ('M72', None, 35.16, -32.68, 16.4),
    ('M75', None, 20.30, -25.75, 20.9),
    ('M79', None, 227.23, -29.35, 12.9),
    ('M30', None, 27.18, -46.84, 8.1),
    ('M53', None, 332.96, 79.76, 17.9),
    ('M68', None, 299.63, 36.05, 10.3),
    ('M107', None, 3.37, 23.01, 6.4),
    ('NGC 6752', None, 336.49, -25.63, 4.0),
    ('NGC 6397', None, 338.17, -11.96, 2.3),
    ('NGC 362', None, 301.53, -46.25, 8.6),
    ('NGC 2808', None, 282.19, -11.25, 9.6),
    ('NGC 6388', None, 345.56, -6.74, 9.9),
    ('NGC 6441', None, 353.53, -5.01, 11.6),
    ('NGC 1851', None, 244.51, -35.04, 12.1),
    ('NGC 288', None, 152.28, -89.38, 8.9),
    ('NGC 3201', None, 277.23, 8.64, 4.9),
    ('NGC 4833', None, 303.60, -8.02, 6.6),
    ('NGC 6541', None, 349.29, -11.19, 7.5),
    ('NGC 6624', None, 2.79, -7.91, 7.9),
    ('NGC 6723', None, 0.07, -17.30, 8.7),
    ('NGC 2419', None, 180.37, 25.24, 82.6),
    ('NGC 7006', None, 63.77, -19.41, 41.2),
    ('Palomar 4', 'Паломар 4', 202.31, 71.80, 108.7),
    ('Palomar 5', 'Паломар 5', 0.85, 45.86, 23.2),
    ('Palomar 14', 'Паломар 14', 28.75, 42.18, 76.5),
    ('NGC 5466', None, 42.15, 73.59, 16.0),
    ('NGC 5053', None, 335.70, 78.95, 17.4),
    ('NGC 6229', None, 73.64, 40.31, 30.5),
    ('NGC 4147', None, 252.85, 77.19, 19.3),
    ('NGC 6934', None, 52.10, -18.89, 15.6),
    ('Terzan 5', 'Терзан 5', 3.84, 1.69, 6.9),
    ('NGC 6522', None, 1.02, -3.93, 7.7),
    ('NGC 6293', None, 357.62, 7.83, 9.5),
    ('NGC 1261', None, 270.54, -52.12, 16.3),
    ('NGC 5824', None, 332.55, 22.07, 32.1),
    ('NGC 5694', None, 331.06, 30.36, 35.0),
    ('NGC 6101', None, 317.75, -15.82, 15.4),
    ('NGC 6352', None, 341.42, -7.17, 5.6),
    ('NGC 6362', None, 325.55, -17.57, 7.6),
    ('NGC 6584', None, 342.14, -16.41, 13.5),
    ('NGC 7492', None, 53.39, -63.48, 26.3),
    ('NGC 5897', None, 342.95, 30.29, 12.5),
    ('NGC 6144', None, 351.93, 15.70, 8.9),
    ('NGC 6712', None, 25.35, -4.32, 6.9),
    ('NGC 5286', None, 311.61, 10.57, 11.7),
    ('NGC 5986', None, 337.02, 13.27, 10.4),
    ('NGC 6304', None, 355.83, 5.38, 5.9),
    ('NGC 6316', None, 357.18, 5.76, 10.4),
    ('NGC 6356', None, 6.72, 10.22, 15.1),
    ('NGC 6544', None, 5.84, -2.20, 3.0),
    ('NGC 6535', None, 27.18, 10.44, 6.8),
    ('NGC 6760', None, 36.11, -3.92, 7.4),
    ('NGC 4372', None, 300.99, -9.88, 5.8),
    ('NGC 6528', None, 1.14, -4.17, 7.9),
    ('NGC 6287', None, 0.13, 11.02, 9.4),
    ('NGC 6235', None, 358.92, 13.52, 11.5),
    ('NGC 6426', None, 28.09, 16.23, 20.6),
    ('NGC 6717', None, 12.88, -10.90, 7.1),
    ('NGC 5927', None, 326.60, 4.86, 7.7),
    ('NGC 6366', None, 18.41, 16.04, 3.5),
    ('NGC 6553', None, 5.25, -3.02, 6.0),
    ('NGC 6539', None, 20.80, 6.78, 7.8),
    ('NGC 6342', None, 4.90, 9.72, 8.5),
    ('NGC 6325', None, 0.97, 8.00, 7.8),
    ('NGC 6355', None, 359.58, 5.43, 9.2),
    ('NGC 6401', None, 3.45, 3.98, 10.6),
    ('NGC 6440', None, 7.73, 3.80, 8.5),
    ('NGC 6558', None, 0.20, -6.02, 7.4),
    ('NGC 6569', None, 0.48, -6.68, 10.9),
    ('NGC 6638', None, 7.90, -7.15, 9.4),
    ('NGC 6642', None, 9.81, -6.44, 8.1),
    ('NGC 6652', None, 1.53, -11.38, 10.0),
    ('NGC 6453', None, 355.72, -3.87, 11.6),
    ('Djorgovski 2', 'Джорговски 2', 2.76, -2.51, 6.3),
    ('NGC 6380', None, 350.18, -3.42, 10.9),
    ('NGC 6256', None, 347.79, 3.31, 10.3),
    ('NGC 6496', None, 348.03, -10.01, 11.3),
]

# Milky Way objects: en, ru, ky or None, type, l, b, distance ly.
NEBULAE = [
    ('Orion Nebula', 'Туманность Ориона', 'Орион тумандуулугу', 'emission', 209.01, -19.38, 1344),
    ('Pleiades', 'Плеяды', 'Үркөр', 'open', 166.57, -23.52, 444),
    ('Hyades', 'Гиады', None, 'open', 180.06, -22.34, 153),
    ('Crab Nebula', 'Крабовидная туманность', None, 'snr', 184.56, -5.78, 6500),
    ('Eagle Nebula', 'Туманность Орёл', None, 'emission', 16.95, 0.79, 5700),
    ('Lagoon Nebula', 'Туманность Лагуна', None, 'emission', 6.04, -1.20, 4100),
    ('Carina Nebula', 'Туманность Киля', None, 'emission', 287.60, -0.63, 7500),
    ('Ring Nebula', 'Туманность Кольцо', None, 'planetary', 63.17, 13.98, 2570),
    ('Helix Nebula', 'Туманность Улитка', None, 'planetary', 36.16, -57.12, 650),
    ("Cat's Eye Nebula", 'Туманность Кошачий Глаз', None, 'planetary', 96.47, 29.95, 3300),
    ('Omega Nebula', 'Туманность Омега', None, 'emission', 15.06, -0.69, 5500),
    ('Trifid Nebula', 'Туманность Трёхраздельная', None, 'emission', 7.00, -0.27, 4100),
    ('Rosette Nebula', 'Туманность Розетка', None, 'emission', 206.31, -2.07, 5200),
    ('Horsehead Nebula', 'Туманность Конская Голова', None, 'dark', 206.95, -16.60, 1375),
    ('Flame Nebula', 'Туманность Пламя', None, 'emission', 206.53, -16.36, 1350),
    ('Veil Nebula', 'Туманность Вуаль', None, 'snr', 74.00, -8.50, 2400),
    ('North America Nebula', 'Туманность Северная Америка', None, 'emission', 85.60, -0.70, 2590),
    ('Dumbbell Nebula', 'Туманность Гантель', None, 'planetary', 60.84, -3.70, 1360),
    ('Owl Nebula', 'Туманность Сова', None, 'planetary', 148.49, 57.06, 2030),
    ('Butterfly Nebula', 'Туманность Бабочка', None, 'planetary', 349.51, 1.06, 3400),
    ('Praesepe', 'Ясли', None, 'open', 205.92, 32.48, 577),
    ('Double Cluster', 'Хи и аш Персея', None, 'open', 134.63, -3.72, 7500),
    ('Wild Duck Cluster', 'Скопление Дикая Утка', None, 'open', 27.31, -2.78, 6200),
    ('Jewel Box', 'Шкатулка с драгоценностями', None, 'open', 303.21, 2.50, 6400),
    ('Ptolemy Cluster', 'Скопление Птолемея', None, 'open', 355.86, -4.50, 980),
    ('Butterfly Cluster', 'Скопление Бабочка', None, 'open', 356.58, -0.73, 1590),
    ('Christmas Tree Cluster', 'Скопление Рождественская Ёлка', None, 'open', 202.94, 2.20, 2400),
    ('Coalsack', 'Угольный Мешок', None, 'dark', 301.00, -1.00, 600),
    ('Rho Ophiuchi Cloud', 'Облако ро Змееносца', None, 'dark', 353.00, 17.00, 460),
    ('California Nebula', 'Туманность Калифорния', None, 'emission', 160.60, -12.10, 1000),
    ('Heart Nebula', 'Туманность Сердце', None, 'emission', 134.70, 0.90, 7500),
    ('Bubble Nebula', 'Туманность Пузырь', None, 'emission', 112.21, 0.22, 7100),
    ('Vela Supernova Remnant', 'Остаток сверхновой в Парусах', None, 'snr', 263.90, -3.30, 800),
    ('Cassiopeia A', 'Кассиопея A', None, 'snr', 111.73, -2.13, 11000),
    ("Tycho's Supernova Remnant", 'Остаток сверхновой Тихо', None, 'snr', 120.09, 1.42, 8000),
    ('Cygnus X-1', 'Лебедь X-1', None, 'blackhole', 71.33, 3.07, 7200),
    ('Sagittarius A*', 'Стрелец A*', None, 'blackhole', 359.944, -0.046, 26000),
]

# Local Group (McConnachie 2012 and later): en, ru, ky, RA "h m s", Dec "d m s", D kpc, Mv, type, radius ly, incl.
LOCAL_GROUP = [
    ('Large Magellanic Cloud', 'Большое Магелланово Облако', 'Чоң Магеллан булуту',
     '05 23 34.5', '-69 45 22', 50.0, -18.1, 'irregular', 16000, 35),
    ('Small Magellanic Cloud', 'Малое Магелланово Облако', 'Кичи Магеллан булуту',
     '00 52 44.8', '-72 49 43', 64.0, -16.8, 'irregular', 9000, None),
    ('Andromeda Galaxy', 'Галактика Андромеды', 'Андромеда галактикасы',
     '00 42 44.3', '+41 16 09', 778.0, -21.5, 'spiral', 110000, 77),
    ('Triangulum Galaxy', 'Галактика Треугольника', 'Үч бурчтук галактикасы',
     '01 33 50.9', '+30 39 37', 840.0, -18.8, 'spiral', 30000, 55),
    ('M32', None, None, '00 42 41.8', '+40 51 55', 805.0, -16.4, 'elliptical', 3300, None),
    ('M110', None, None, '00 40 22.1', '+41 41 07', 824.0, -16.5, 'dE', 8000, None),
    ('NGC 185', None, None, '00 38 58.0', '+48 20 15', 617.0, -14.8, 'dE', 3000, None),
    ('NGC 147', None, None, '00 33 12.1', '+48 30 32', 676.0, -14.6, 'dE', 4000, None),
    ('IC 10', None, None, '00 20 17.3', '+59 18 14', 794.0, -15.0, 'dIrr', 2500, None),
    ('IC 1613', None, None, '01 04 47.8', '+02 07 04', 755.0, -15.2, 'dIrr', 5000, None),
    ("Barnard's Galaxy", 'Галактика Барнарда', None, '19 44 56.6', '-14 47 21', 459.0, -15.2, 'dIrr', 3500, None),
    ('Wolf-Lundmark-Melotte', 'Галактика Вольфа — Лундмарка — Мелотта', None,
     '00 01 58.2', '-15 27 39', 933.0, -14.2, 'dIrr', 4000, None),
    ('Sagittarius Dwarf', 'Карликовая галактика в Стрельце', None,
     '18 55 19.5', '-30 32 43', 26.0, -13.5, 'dSph', 10000, None),
    ('Canis Major Dwarf', 'Карликовая галактика в Большом Псе', None,
     '07 12 35.0', '-27 40 00', 7.7, -14.4, 'irregular', 5000, None),
    ('Fornax Dwarf', 'Карликовая галактика в Печи', None, '02 39 59.3', '-34 26 57', 147.0, -13.4, 'dSph', 3000, None),
    ('Sculptor Dwarf', 'Карликовая галактика в Скульпторе', None,
     '01 00 09.4', '-33 42 33', 86.0, -10.8, 'dSph', 1500, None),
    ('Leo I', 'Лев I', None, '10 08 28.1', '+12 18 23', 254.0, -12.0, 'dSph', 1200, None),
    ('Leo II', 'Лев II', None, '11 13 28.8', '+22 09 06', 233.0, -9.8, 'dSph', 600, None),
    ('Ursa Minor Dwarf', 'Карликовая галактика в Малой Медведице', None,
     '15 09 08.5', '+67 13 21', 76.0, -8.8, 'dSph', 1300, None),
    ('Draco Dwarf', 'Карликовая галактика в Драконе', None, '17 20 12.4', '+57 54 55', 76.0, -8.8, 'dSph', 900, None),
    ('Carina Dwarf', 'Карликовая галактика в Киле', None, '06 41 36.7', '-50 57 58', 105.0, -9.1, 'dSph', 1000, None),
    ('Sextans Dwarf', 'Карликовая галактика в Секстанте', None,
     '10 13 03.0', '-01 36 53', 86.0, -9.3, 'dSph', 2300, None),
    ('Bootes I', 'Волопас I', None, '14 00 06.0', '+14 30 00', 66.0, -6.3, 'dSph', 800, None),
    ('Bootes II', 'Волопас II', None, '13 58 00.0', '+12 51 00', 42.0, -2.7, 'dSph', 170, None),
    ('Ursa Major I', 'Большая Медведица I', None, '10 34 52.8', '+51 55 12', 97.0, -5.5, 'dSph', 1000, None),
    ('Ursa Major II', 'Большая Медведица II', None, '08 51 30.0', '+63 07 48', 32.0, -4.2, 'dSph', 500, None),
    ('Canes Venatici I', 'Гончие Псы I', None, '13 28 03.5', '+33 33 21', 218.0, -8.6, 'dSph', 1800, None),
    ('Canes Venatici II', 'Гончие Псы II', None, '12 57 10.0', '+34 19 15', 160.0, -4.9, 'dSph', 250, None),
    ('Coma Berenices Dwarf', 'Волосы Вероники I', None, '12 26 59.0', '+23 54 15', 44.0, -4.1, 'dSph', 250, None),
    ('Hercules Dwarf', 'Геркулес I', None, '16 31 02.0', '+12 47 30', 132.0, -6.6, 'dSph', 1100, None),
    ('Leo IV', 'Лев IV', None, '11 32 57.0', '-00 32 00', 154.0, -5.8, 'dSph', 500, None),
    ('Leo V', 'Лев V', None, '11 31 09.6', '+02 13 12', 178.0, -5.2, 'dSph', 300, None),
    ('Segue 1', 'Сегуэ 1', None, '10 07 04.0', '+16 04 55', 23.0, -1.5, 'dSph', 100, None),
    ('Segue 2', 'Сегуэ 2', None, '02 19 16.0', '+20 10 31', 35.0, -2.5, 'dSph', 120, None),
    ('Willman 1', 'Уиллман 1', None, '10 49 21.0', '+51 03 00', 38.0, -2.7, 'dSph', 80, None),
    ('Pisces II', 'Рыбы II', None, '22 58 31.0', '+05 57 09', 182.0, -5.0, 'dSph', 200, None),
    ('Crater II', 'Чаша II', None, '11 49 14.4', '-18 24 47', 117.0, -8.2, 'dSph', 3500, None),
    ('Antlia 2', 'Насос 2', None, '09 35 33.0', '-36 46 02', 132.0, -9.0, 'dSph', 9300, None),
    ('Reticulum II', 'Сетка II', None, '03 35 42.0', '-54 03 00', 30.0, -2.7, 'dSph', 100, None),
    ('Tucana II', 'Тукан II', None, '22 52 16.0', '-58 34 08', 57.0, -3.9, 'dSph', 400, None),
    ('Eridanus II', 'Эридан II', None, '03 44 21.0', '-43 32 00', 366.0, -7.1, 'dSph', 900, None),
    ('Hydrus I', 'Южная Гидра I', None, '02 29 33.0', '-79 18 32', 28.0, -4.7, 'dSph', 170, None),
    ('Carina II', 'Киль II', None, '07 36 26.0', '-57 59 57', 37.0, -4.5, 'dSph', 300, None),
    ('Aquarius II', 'Водолей II', None, '22 33 56.0', '-09 19 39', 108.0, -4.4, 'dSph', 400, None),
    ('Sagittarius II', 'Стрелец II', None, '19 52 40.5', '-22 04 05', 67.0, -5.2, 'dSph', 120, None),
    ('Andromeda I', 'Андромеда I', None, '00 45 39.8', '+38 02 28', 727.0, -11.7, 'dSph', 2200, None),
    ('Andromeda II', 'Андромеда II', None, '01 16 29.8', '+33 25 09', 630.0, -12.4, 'dSph', 3500, None),
    ('Andromeda III', 'Андромеда III', None, '00 35 33.8', '+36 29 52', 723.0, -10.0, 'dSph', 1500, None),
    ('Andromeda V', 'Андромеда V', None, '01 10 17.1', '+47 37 41', 742.0, -9.1, 'dSph', 1000, None),
    ('Pegasus Dwarf Spheroidal', 'Карликовая сфероидальная галактика в Пегасе', None,
     '23 51 46.3', '+24 34 57', 783.0, -11.3, 'dSph', 1500, None),
    ('Cassiopeia Dwarf', 'Карликовая галактика в Кассиопее', None,
     '23 26 31.7', '+50 40 33', 762.0, -12.6, 'dSph', 2000, None),
    ('Andromeda IX', 'Андромеда IX', None, '00 52 53.0', '+43 11 45', 600.0, -8.1, 'dSph', 1100, None),
    ('Andromeda X', 'Андромеда X', None, '01 06 33.7', '+44 48 16', 670.0, -7.6, 'dSph', 700, None),
    ('Andromeda XIV', 'Андромеда XIV', None, '00 51 35.0', '+29 41 49', 793.0, -8.4, 'dSph', 1000, None),
    ('Andromeda XV', 'Андромеда XV', None, '01 14 18.7', '+38 07 03', 630.0, -9.4, 'dSph', 800, None),
    ('Andromeda XVI', 'Андромеда XVI', None, '00 59 29.8', '+32 22 36', 525.0, -9.2, 'dSph', 450, None),
    ('Andromeda XIX', 'Андромеда XIX', None, '00 19 32.1', '+35 02 37', 821.0, -9.2, 'dSph', 5000, None),
    ('Andromeda XXI', 'Андромеда XXI', None, '23 54 47.7', '+42 28 15', 827.0, -9.9, 'dSph', 2800, None),
    ('Andromeda XXIII', 'Андромеда XXIII', None, '01 29 21.8', '+38 43 08', 748.0, -10.2, 'dSph', 3500, None),
    ('Andromeda XXV', 'Андромеда XXV', None, '00 30 08.9', '+46 51 07', 812.0, -9.7, 'dSph', 2400, None),
    ('Andromeda XXVIII', 'Андромеда XXVIII', None, '22 32 41.2', '+31 12 58', 650.0, -8.5, 'dSph', 700, None),
    ('Cassiopeia III', 'Кассиопея III', None, '00 35 59.4', '+51 33 35', 772.0, -12.3, 'dSph', 4000, None),
    ('Pegasus Dwarf Irregular', 'Карликовая неправильная галактика в Пегасе', None,
     '23 28 36.3', '+14 44 35', 920.0, -12.2, 'dIrr', 2500, None),
    ('Leo A', 'Лев A', None, '09 59 26.5', '+30 44 47', 798.0, -12.1, 'dIrr', 2300, None),
    ('Aquarius Dwarf', 'Карликовая галактика в Водолее', None,
     '20 46 51.8', '-12 50 53', 1071.0, -10.6, 'dTrans', 1400, None),
    ('Sagittarius Dwarf Irregular', 'Карликовая неправильная галактика в Стрельце', None,
     '19 29 59.0', '-17 40 41', 1067.0, -11.5, 'dIrr', 1400, None),
    ('Tucana Dwarf', 'Карликовая галактика в Тукане', None, '22 41 49.6', '-64 25 10', 887.0, -9.5, 'dSph', 700, None),
    ('Cetus Dwarf', 'Карликовая галактика в Ките', None, '00 26 11.0', '-11 02 40', 755.0, -11.2, 'dSph', 1500, None),
    ('Phoenix Dwarf', 'Карликовая галактика в Фениксе', None,
     '01 51 06.3', '-44 26 41', 415.0, -9.9, 'dTrans', 1000, None),
    ('LGS 3', 'LGS 3', None, '01 03 55.0', '+21 53 06', 769.0, -10.1, 'dTrans', 1100, None),
    ('Leo T', 'Лев T', None, '09 34 53.4', '+17 03 05', 409.0, -8.0, 'dTrans', 400, None),
    ('NGC 3109', None, None, '10 03 06.9', '-26 09 35', 1300.0, -14.9, 'dIrr', 10000, None),
    ('Sextans A', 'Секстант A', None, '10 11 00.8', '-04 41 34', 1432.0, -14.3, 'dIrr', 4000, None),
    ('Sextans B', 'Секстант B', None, '10 00 00.1', '+05 19 56', 1426.0, -14.5, 'dIrr', 3500, None),
    ('Antlia Dwarf', 'Карликовая галактика в Насосе', None,
     '10 04 04.1', '-27 19 52', 1349.0, -10.4, 'dTrans', 1100, None),
    ('UGC 4879', None, None, '09 16 02.2', '+52 50 24', 1361.0, -12.5, 'dIrr', 1200, None),
    ('IC 5152', None, None, '22 02 41.5', '-51 17 47', 1950.0, -15.6, 'dIrr', 3200, None),
    ('Leo P', 'Лев P', None, '10 21 45.1', '+18 05 17', 1620.0, -9.4, 'dIrr', 600, None),
]

# Groups, clusters, superclusters, walls and voids: en, ru, ky, kind, l, b, distance Mly, radius Mly.
# Where the source gives J2000 RA/Dec, l and b are None and the RA/Dec degrees follow.
SUPERCLUSTERS = [
    ('Local Group', 'Местная группа', 'Жергиликтүү топ', 'cluster', 121.0, -21.5, 1.2, 5.0),
    ('M81 Group', 'Группа M81', None, 'cluster', 142.1, 40.9, 12.0, 1.5),
    ('Sculptor Group', 'Группа Скульптора', None, 'cluster', 97.4, -88.0, 11.4, 2.5),
    ('Centaurus A Group', 'Группа Центавра A', None, 'cluster', 309.5, 19.4, 12.0, 2.0),
    ('Leo Triplet', 'Триплет Льва', None, 'cluster', 241.97, 64.42, 35.0, 0.5),
    ('Virgo Cluster', 'Скопление Девы', None, 'cluster', 283.8, 74.5, 54.0, 7.5),
    ('Fornax Cluster', 'Скопление Печи', None, 'cluster', 236.7, -53.6, 62.0, 3.0),
    ('Virgo Supercluster', 'Сверхскопление Девы', None, 'supercluster', 283.8, 74.5, 30.0, 55.0),
    ('Local Void', 'Местный войд', None, 'void', 32.0, 18.0, 75.0, 75.0),
    ('Hydra Cluster', 'Скопление Гидры', None, 'cluster', 269.6, 26.5, 158.0, 5.0),
    ('Centaurus Cluster', 'Скопление Центавра', None, 'cluster', 302.4, 21.6, 170.0, 6.0),
    ('Hydra-Centaurus Supercluster', 'Сверхскопление Гидры — Центавра', None,
     'supercluster', 290.0, 20.0, 170.0, 70.0),
    ('Norma Cluster', 'Скопление Наугольника', None, 'cluster', 325.3, -7.3, 220.0, 5.0),
    ('Great Attractor', 'Великий аттрактор', None, 'supercluster', 307.0, 9.0, 250.0, 50.0),
    ('Pavo-Indus Supercluster', 'Сверхскопление Павлина — Индейца', None,
     'supercluster', 332.0, -30.0, 200.0, 60.0),
    ('Laniakea', 'Ланиакея', None, 'supercluster', 307.0, 9.0, 200.0, 260.0),
    ('Perseus Cluster', 'Скопление Персея', None, 'cluster', 150.6, -13.3, 240.0, 6.0),
    ('Perseus-Pisces Supercluster', 'Сверхскопление Персея — Рыб', None,
     'supercluster', 140.0, -20.0, 250.0, 80.0),
    ('Coma Cluster', 'Скопление Волос Вероники', None, 'cluster', 58.1, 88.0, 321.0, 10.0),
    ('Coma Supercluster', 'Сверхскопление Волос Вероники', None, 'supercluster', 50.0, 85.0, 300.0, 50.0),
    ('CfA2 Great Wall', 'Великая стена CfA2', None, 'wall', 60.0, 80.0, 300.0, 250.0),
    ('Leo Supercluster', 'Сверхскопление Льва', None, 'supercluster', 234.8, 73.0, 400.0, 60.0),
    ('Hercules Supercluster', 'Сверхскопление Геркулеса', None, 'supercluster', 31.5, 44.5, 500.0, 75.0),
    ('Shapley Supercluster', 'Сверхскопление Шепли', None, 'supercluster', 312.0, 31.0, 650.0, 100.0),
    ('Bootes Void', 'Войд Волопаса', None, 'void', None, None, 700.0, 165.0, 222.5, 46.0),
    ('Horologium-Reticulum Supercluster', 'Сверхскопление Часов — Сетки', None,
     'supercluster', None, None, 700.0, 275.0, 49.75, -50.0),
    ('Corona Borealis Supercluster', 'Сверхскопление Северной Короны', None,
     'supercluster', None, None, 946.0, 50.0, 232.0, 29.0),
    ('Sloan Great Wall', 'Великая стена Слоуна', None, 'wall', None, None, 1370.0, 690.0, 195.0, 0.0),
    ('Pisces-Cetus Supercluster Complex', 'Комплекс сверхскоплений Рыб — Кита', None,
     'supercluster', None, None, 1000.0, 500.0, 15.0, -10.0),
    ('Eridanus Supervoid', 'Сверхвойд Эридана', None, 'void', None, None, 3000.0, 500.0, 48.75, -19.0),
    ('Bullet Cluster', 'Скопление Пуля', None, 'cluster', None, None, 3700.0, 3.0, 104.6, -55.95),
]

# Major moons: en, ru, ky, planet, a km, e, i deg, period days (negative: retrograde), radius km.
MOONS = [
    ('Moon', 'Луна', 'Ай', 'Earth', 384400, 0.0549, 5.145, 27.321661, 1737.4),
    ('Phobos', 'Фобос', None, 'Mars', 9376, 0.0151, 1.093, 0.31891, 11.08),
    ('Deimos', 'Деймос', None, 'Mars', 23463.2, 0.00033, 0.93, 1.263, 6.2),
    ('Io', 'Ио', None, 'Jupiter', 421700, 0.0041, 0.050, 1.769138, 1821.6),
    ('Europa', 'Европа', None, 'Jupiter', 671034, 0.009, 0.470, 3.551181, 1560.8),
    ('Ganymede', 'Ганимед', None, 'Jupiter', 1070412, 0.0013, 0.20, 7.154553, 2634.1),
    ('Callisto', 'Каллисто', None, 'Jupiter', 1882709, 0.0074, 0.192, 16.689017, 2410.3),
    ('Amalthea', 'Амальтея', None, 'Jupiter', 181366, 0.0032, 0.374, 0.498179, 83.5),
    ('Himalia', 'Гималия', None, 'Jupiter', 11461000, 0.162, 27.5, 250.56, 70),
    ('Mimas', 'Мимас', None, 'Saturn', 185539, 0.0196, 1.574, 0.942422, 198.2),
    ('Enceladus', 'Энцелад', None, 'Saturn', 237948, 0.0047, 0.009, 1.370218, 252.1),
    ('Tethys', 'Тефия', None, 'Saturn', 294619, 0.0001, 1.12, 1.887802, 531.1),
    ('Dione', 'Диона', None, 'Saturn', 377396, 0.0022, 0.019, 2.736915, 561.4),
    ('Rhea', 'Рея', None, 'Saturn', 527108, 0.0013, 0.345, 4.518212, 763.8),
    ('Titan', 'Титан', None, 'Saturn', 1221870, 0.0288, 0.349, 15.945, 2574.7),
    ('Hyperion', 'Гиперион', None, 'Saturn', 1481010, 0.123, 0.43, 21.276, 135),
    ('Iapetus', 'Япет', None, 'Saturn', 3560820, 0.0286, 15.47, 79.3215, 734.5),
    ('Phoebe', 'Феба', None, 'Saturn', 12960000, 0.1562, 175.3, 550.31, 106.5),
    ('Miranda', 'Миранда', None, 'Uranus', 129390, 0.0013, 4.232, 1.413479, 235.8),
    ('Ariel', 'Ариэль', None, 'Uranus', 191020, 0.0012, 0.260, 2.520379, 578.9),
    ('Umbriel', 'Умбриэль', None, 'Uranus', 266000, 0.0039, 0.205, 4.144177, 584.7),
    ('Titania', 'Титания', None, 'Uranus', 435910, 0.0011, 0.340, 8.705872, 788.4),
    ('Oberon', 'Оберон', None, 'Uranus', 583520, 0.0014, 0.058, 13.463239, 761.4),
    ('Proteus', 'Протей', None, 'Neptune', 117647, 0.0005, 0.039, 1.122315, 210),
    ('Triton', 'Тритон', None, 'Neptune', 354759, 0.000016, 156.885, 5.876854, 1353.4),
    ('Nereid', 'Нереида', None, 'Neptune', 5513818, 0.7507, 7.090, 360.13, 170),
    ('Charon', 'Харон', None, 'Pluto', 19591, 0.0002, 0.08, 6.38723, 606),
]


def parse_angle(text, hours=False):
    sign = -1.0 if text.strip().startswith('-') else 1.0
    parts = [abs(float(p)) for p in text.replace('+', '').replace('-', '').split()]
    value = parts[0] + parts[1] / 60.0 + parts[2] / 3600.0
    return sign * value * (15.0 if hours else 1.0)


# J2000 equatorial to galactic rotation (IAU, Hipparcos values).
EQ_TO_GAL = [
    [-0.0548755604, -0.8734370902, -0.4838350155],
    [0.4941094279, -0.4448296300, 0.7469822445],
    [-0.8676661490, -0.1980763734, 0.4559837762],
]


def eq_to_gal(ra_deg, dec_deg):
    ra = math.radians(ra_deg)
    dec = math.radians(dec_deg)
    v = [math.cos(dec) * math.cos(ra), math.cos(dec) * math.sin(ra), math.sin(dec)]
    g = [sum(EQ_TO_GAL[i][k] * v[k] for k in range(3)) for i in range(3)]
    lon = math.degrees(math.atan2(g[1], g[0])) % 360.0
    lat = math.degrees(math.asin(max(-1.0, min(1.0, g[2]))))
    return lon, lat


def galactocentric(lon, lat, dist, sun_x=SUN_X, sun_z=SUN_Z):
    lr = math.radians(lon)
    br = math.radians(lat)
    return (dist * math.cos(br) * math.cos(lr) + sun_x, dist * math.cos(br) * math.sin(lr),
            dist * math.sin(br) + sun_z)


def named(en, ru, ky):
    ru = ru or en
    return {'en': en, 'ru': ru, 'ky': ky or ru}


def build_clusters():
    out = []
    seen = set()
    for en, ru, lon, lat, kpc in GLOBULARS:
        if en in seen:
            continue
        seen.add(en)
        d = kpc * LY_PER_KPC
        x, y, z = galactocentric(lon, lat, d)
        item = named(en, ru, None)
        item.update({'x': rnd(x, 0), 'y': rnd(y, 0), 'z': rnd(z, 0), 'd': rnd(d, -1)})
        out.append(item)
    return out


def build_nebulae():
    out = []
    for en, ru, ky, kind, lon, lat, d in NEBULAE:
        x, y, z = galactocentric(lon, lat, d)
        item = named(en, ru, ky)
        item.update({'type': kind, 'x': rnd(x, 1), 'y': rnd(y, 1), 'z': rnd(z, 1), 'd': rnd(d, 0)})
        out.append(item)
    return out


def build_localgroup():
    out = [{'en': 'Milky Way', 'ru': 'Млечный Путь', 'ky': 'Саманчынын жолу', 'x': 0, 'y': 0, 'z': 0,
            'd': 26000, 'type': 'spiral', 'mv': -20.9, 'r': 50000, 'incl': 0}]
    for en, ru, ky, ra, dec, kpc, mv, kind, radius, incl in LOCAL_GROUP:
        lon, lat = eq_to_gal(parse_angle(ra, hours=True), parse_angle(dec))
        d = kpc * LY_PER_KPC
        x, y, z = galactocentric(lon, lat, d)
        item = named(en, ru, ky)
        item.update({'x': rnd(x, -2), 'y': rnd(y, -2), 'z': rnd(z, -2), 'd': rnd(d, -2), 'type': kind,
                     'mv': mv, 'r': radius})
        if incl is not None:
            item['incl'] = incl
        out.append(item)
    out.sort(key=lambda g: g['d'])
    return out


def build_superclusters():
    out = []
    for row in SUPERCLUSTERS:
        en, ru, ky, kind, lon, lat, mly, radius = row[:8]
        if lon is None:
            lon, lat = eq_to_gal(row[8], row[9])
        x, y, z = galactocentric(lon, lat, mly, SUN_X / 1e6, SUN_Z / 1e6)
        item = named(en, ru, ky)
        item.update({'kind': kind, 'x': rnd(x, 2), 'y': rnd(y, 2), 'z': rnd(z, 2), 'r': radius})
        out.append(item)
    return out


def build_moons():
    out = []
    for en, ru, ky, planet, a, e, i, period, r in MOONS:
        item = named(en, ru, ky)
        item.update({'planet': planet, 'a': a, 'e': e, 'i': i, 'period': period, 'r': r})
        out.append(item)
    return out


def build():
    sizes = {}
    sizes['clusters.json'] = dump_json('clusters.json', build_clusters())
    sizes['nebulae.json'] = dump_json('nebulae.json', build_nebulae())
    sizes['localgroup.json'] = dump_json('localgroup.json', build_localgroup())
    sizes['superclusters.json'] = dump_json('superclusters.json', build_superclusters())
    sizes['moons.json'] = dump_json('moons.json', build_moons())
    return sizes
