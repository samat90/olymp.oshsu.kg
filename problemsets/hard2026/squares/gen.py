import random
import sys
# gen.py lo hi seed : one N in [lo, hi]; lo == hi gives exactly that N
lo, hi, seed = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
print(random.Random(seed).randint(lo, hi))
