"""Draw the installer's side and header pictures (BMP, as NSIS wants) from the TT icon."""
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ICON = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "suno2daw" / "data" / "icon.ico"
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parent
BG, GRID, TEXT, SUB, ORANGE = (26, 25, 24), (44, 42, 40), (232, 230, 227), (150, 146, 140), (217, 119, 87)
S = 2  # draw at 2x, then shrink, for smooth edges


def font(size, bold=True):
    for f in ["DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf", "arialbd.ttf" if bold else "arial.ttf"]:
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default()


def logo(size):
    ico = Image.open(ICON)
    ico.size = max(ico.info["sizes"])
    return ico.convert("RGBA").resize((size, size), Image.LANCZOS)


def side():
    w, h = 164 * S, 314 * S
    im = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(im)
    for x in range(0, w, 20 * S):                      # beat grid
        d.line([(x, 0), (x, h)], fill=GRID, width=S if (x // (20 * S)) % 4 else 2 * S)
    for y in range(0, h, 20 * S):
        d.line([(0, y), (w, y)], fill=GRID, width=S)
    lg = logo(96 * S)
    im.paste(lg, ((w - lg.width) // 2, 70 * S), lg)
    f1, f2 = font(17 * S), font(9 * S, bold=False)
    for txt, f, y, col in [("TempoTamer", f1, 186 * S, TEXT), ("AI music, on the grid", f2, 212 * S, SUB)]:
        tw = d.textlength(txt, font=f)
        d.text(((w - tw) / 2, y), txt, font=f, fill=col)
    d.rounded_rectangle([(w // 2 - 14 * S, 236 * S), (w // 2 + 14 * S, 239 * S)], radius=2 * S, fill=ORANGE)
    im.resize((164, 314), Image.LANCZOS).save(OUT / "side.bmp")


def header():
    w, h = 150 * S, 57 * S
    im = Image.new("RGB", (w, h), (255, 255, 255))
    d = ImageDraw.Draw(im)
    lg = logo(36 * S)
    im.paste(lg, (w - lg.width - 10 * S, (h - lg.height) // 2), lg)
    im.resize((150, 57), Image.LANCZOS).save(OUT / "header.bmp")


side()
header()
print("ok", OUT)
