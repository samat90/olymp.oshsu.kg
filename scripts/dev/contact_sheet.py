"""Tile screenshots into one image: contact_sheet.py OUT.jpg HEIGHT file1 file2 ..."""
import sys
from PIL import Image
out, hmax, files = sys.argv[1], int(sys.argv[2]), sys.argv[3:]
ims = [Image.open(f).convert('RGB') for f in files]
ims = [i.crop((0, 0, i.width, min(i.height, hmax))) for i in ims]
W = sum(i.width for i in ims) + 8 * (len(ims) - 1)
sheet = Image.new('RGB', (W, max(i.height for i in ims)), (200, 200, 200))
x = 0
for i in ims:
    sheet.paste(i, (x, 0)); x += i.width + 8
sheet.save(out, quality=70)
