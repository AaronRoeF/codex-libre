"""Topo map test: can a USGS US Topo sheet become a legible 16-grey page?

A throwaway test, kept because it answers the question. It is not the
build pipeline. See entry 1 of BUILD-LOG.md for what it showed.

What it does:
  1. Opens one US Topo GeoPDF.
  2. Deletes the large raster images on the page. Those are the aerial
     photo tiles, and they turn a grey render into mush.
  3. Renders the remaining line work in grey at 300 and 200 dots per inch.
  4. Reduces each render to 16 greys and saves it as a PNG.
  5. Saves two screen-sized crops: 1072 x 1448 and 480 x 800.

Usage:
  pip install pymupdf pillow
  python render_topo_test.py <sheet.pdf> <output-directory>

Get a sheet from the USGS download service:
  https://tnmaccess.nationalmap.gov/api/v1/docs
"""
import sys, os
import pymupdf
from PIL import Image

src, out = sys.argv[1], sys.argv[2]
doc = pymupdf.open(src)
page = doc[0]
imgs = page.get_images(full=True)
big = [i for i in imgs if i[2] * i[3] >= 256 * 256]
print("images:", len(imgs), "large (>=256x256):", len(big))
for i in big:
    page.delete_image(i[0])

def render(dpi):
    pix = page.get_pixmap(matrix=pymupdf.Matrix(dpi / 72, dpi / 72), colorspace=pymupdf.csGRAY, alpha=False)
    return Image.frombytes("L", (pix.width, pix.height), pix.samples)

def to16(img):
    return img.point(lambda v: (v // 17) * 17)

for dpi in (300, 200):
    img = to16(render(dpi))
    full = os.path.join(out, "vec-full-%ddpi.png" % dpi)
    img.save(full, optimize=True)
    print("full sheet @%d dpi: %dx%d px, %.1f MB as 16-grey PNG" % (dpi, img.width, img.height, os.path.getsize(full) / 1e6))
    x0, y0 = int(img.width * 0.30), int(img.height * 0.40)
    img.crop((x0, y0, x0 + 1072, y0 + 1448)).save(os.path.join(out, "vec-kobo-%ddpi.png" % dpi))
    img.crop((x0, y0, x0 + 480, y0 + 800)).save(os.path.join(out, "vec-x4-%ddpi.png" % dpi))
