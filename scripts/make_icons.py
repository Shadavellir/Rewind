"""Regenerate all Tauri icon assets in the grayscale Rewind palette.

Usage:  .venv\\Scripts\\python.exe scripts\\make_icons.py
Writes into src-tauri\\icons\\: all .png sizes, icon.ico and icon.icns.
"""
import struct
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src-tauri" / "icons"

BG = (22, 22, 24, 255)          # #161618
RING = (228, 228, 231, 255)     # #E4E4E7
MARK = (244, 244, 245, 255)     # #F4F4F5


def render_master(size: int) -> Image.Image:
    """Render the icon at `size` px with 4x supersampling for clean edges."""
    S = size * 4
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    r = int(S * 0.225)
    d.rounded_rectangle([0, 0, S - 1, S - 1], radius=r, fill=BG)
    # ring inset a little from the edge
    w = max(2, int(S * 0.028))
    m = int(S * 0.045)
    d.rounded_rectangle([m, m, S - m - 1, S - m - 1], radius=int(r * 0.82), outline=RING, width=w)
    # rewind chevrons: two filled left-pointing triangles
    tri = lambda x0, xa, x1: [(int(S * xa), int(S * 0.50)), (int(S * x1), int(S * 0.36)), (int(S * x1), int(S * 0.64))]
    d.polygon(tri(0, 0.27, 0.49), fill=MARK)
    d.polygon(tri(0, 0.51, 0.73), fill=MARK)
    return img.resize((size, size), Image.LANCZOS)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    png_specs = [
        ("32x32.png", 32), ("64x64.png", 64), ("128x128.png", 128),
        ("128x128@2x.png", 256), ("icon.png", 512),
        ("Square30x30Logo.png", 30), ("Square44x44Logo.png", 44),
        ("Square71x71Logo.png", 71), ("Square89x89Logo.png", 89),
        ("Square107x107Logo.png", 107), ("Square142x142Logo.png", 142),
        ("Square150x150Logo.png", 150), ("Square284x284Logo.png", 284),
        ("Square310x310Logo.png", 310), ("StoreLogo.png", 50),
    ]
    for name, px in png_specs:
        render_master(px).save(OUT / name)
    print(f"  {len(png_specs)} pngs")

    # icon.ico (multi-size)
    ico = render_master(256).copy()
    ico.save(OUT / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("  icon.ico")

    # icon.icns (PNG-based entries: ic07=128, ic08=256, ic09=512, ic10=1024)
    entries = b""
    for tag, px in (("ic07", 128), ("ic08", 256), ("ic09", 512), ("ic10", 1024)):
        import io
        buf = io.BytesIO()
        render_master(px).save(buf, format="PNG")
        png = buf.getvalue()
        entries += tag.encode() + struct.pack(">I", 8 + len(png)) + png
    (OUT / "icon.icns").write_bytes(b"icns" + struct.pack(">I", 8 + len(entries)) + entries)
    print("  icon.icns")
    print(f"Icons written to {OUT}")


if __name__ == "__main__":
    main()
