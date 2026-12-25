"""Build the data files and textures of the game «Код Вселенной».

Usage: python scripts/content/cosmos/build_data.py [--only stars,deep,small,exo,tex]
Downloads go to $COSMOS_CACHE (default ~/cosmos_cache), never into the repository.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import deep  # noqa: E402
import exo  # noqa: E402
import small  # noqa: E402
import stars  # noqa: E402
import textures  # noqa: E402
from sources import DATA, TEX  # noqa: E402

PARTS = ['stars', 'deep', 'small', 'exo', 'tex']


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--only', default=','.join(PARTS))
    args = parser.parse_args()
    parts = args.only.split(',')
    sizes = {}
    rows = None
    if 'stars' in parts or 'exo' in parts:
        rows, part = stars.build_stars()
        sizes.update(part)
        sizes.update(stars.build_constellations(rows))
    if 'deep' in parts:
        sizes.update(deep.build())
    if 'small' in parts:
        sizes.update(small.build())
    if 'exo' in parts:
        sizes.update(exo.build(rows))
    if 'tex' in parts:
        sizes.update(textures.build())
    for name in sorted(sizes):
        print('%-24s %9d' % (name, sizes[name]))
    total = sum(p.stat().st_size for d in (DATA, TEX) if d.exists() for p in d.iterdir()
                if p.is_file() and p.name != 'texts.json')
    print('total data+tex (without texts.json): %.2f MB' % (total / 1048576.0))


if __name__ == '__main__':
    main()
