"""Regenerate the embedded PDF font subsets in this directory.

Run manually when glyph coverage or font choices change (see ADR-0004):
    .venv/Scripts/pip install fonttools matplotlib
    .venv/Scripts/python app/fonts/make_subsets.py

Sources: Arial (regular/bold/italic) from C:/Windows/Fonts, DejaVu (free
license, see LICENSE_DEJAVU) from the matplotlib package, and Font Awesome 6
Free (font under OFL, icons under CC BY 4.0) downloaded from the
@fortawesome/fontawesome-free npm package via jsdelivr when not cached locally.
The text subsets keep Latin-1, Latin Extended-A and common punctuation; the icon
subsets keep only the contact/brand glyphs and are drawn as separate fonts
so icons render no matter which text font is selected.
"""

import subprocess
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
CACHE = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/tmp/trackajob-font-src")

TEXT_UNICODES = (
    "U+0020-007E,U+00A0-017F,"
    "U+2013-2014,U+2018-2019,U+201C-201D,U+2022,U+2026,U+2039-203A,"
    "U+20AC,U+2122"
)
ICON_UNICODES = "U+2302,U+260E,U+2709,U+2197"
# Brand glyphs (fa-brands-400) and contact glyphs (fa-solid-900).
BRAND_UNICODES = (
    "U+F09B,U+F296,U+F08C,U+F0E1,U+E61B,U+F099,U+F16C,U+F1CB,U+F167,"
    "U+F17D,U+F1B4,U+F23A,U+F5FA,U+F6CC,U+F09A,U+F16D,U+F171"
)
SOLID_UNICODES = "U+F0E0,U+F095,U+F3C5,U+F0AC,U+F0C1"

FA_URLS = {
    "fa-brands-400.ttf": "https://cdn.jsdelivr.net/npm/@fortawesome/fontawesome-free@6.7.2/webfonts/fa-brands-400.ttf",
    "fa-solid-900.ttf": "https://cdn.jsdelivr.net/npm/@fortawesome/fontawesome-free@6.7.2/webfonts/fa-solid-900.ttf",
}


def fetch(url: str) -> str:
    CACHE.mkdir(parents=True, exist_ok=True)
    dest = CACHE / url.rsplit("/", 1)[-1]
    if not dest.exists():
        urllib.request.urlretrieve(url, dest)
    return str(dest)

SOURCES = {
    "ATS-Sans.ttf": (r"C:/Windows/Fonts/arial.ttf", TEXT_UNICODES),
    "ATS-Sans-Bold.ttf": (r"C:/Windows/Fonts/arialbd.ttf", TEXT_UNICODES),
    "ATS-Sans-Italic.ttf": (r"C:/Windows/Fonts/ariali.ttf", TEXT_UNICODES),
    "DejaVuSerif-Regular.ttf": ("DejaVuSerif.ttf", TEXT_UNICODES),
    "DejaVuSerif-Bold.ttf": ("DejaVuSerif-Bold.ttf", TEXT_UNICODES),
    "DejaVuSerif-Italic.ttf": ("DejaVuSerif-Italic.ttf", TEXT_UNICODES),
    "DejaVuMono-Regular.ttf": ("DejaVuSansMono.ttf", TEXT_UNICODES),
    "DejaVuMono-Bold.ttf": ("DejaVuSansMono-Bold.ttf", TEXT_UNICODES),
    "DejaVuMono-Italic.ttf": ("DejaVuSansMono-Oblique.ttf", TEXT_UNICODES),
    "DejaVuIcons.ttf": ("DejaVuSans.ttf", ICON_UNICODES),
    "FA-Brands.ttf": (FA_URLS["fa-brands-400.ttf"], BRAND_UNICODES),
    "FA-Solid.ttf": (FA_URLS["fa-solid-900.ttf"], SOLID_UNICODES),
}


def dejavu(name: str) -> str:
    import matplotlib

    return str(Path(matplotlib.__file__).parent / "mpl-data" / "fonts" / "ttf" / name)


def main() -> None:
    for out, (src, unicodes) in SOURCES.items():
        if src.startswith("C:/"):
            src_path = src
        elif src.startswith("http"):
            src_path = fetch(src)
        else:
            src_path = dejavu(src)
        subprocess.run(
            [
                sys.executable,
                "-m",
                "fontTools.subset",
                src_path,
                f"--output-file={HERE / out}",
                f"--unicodes={unicodes}",
                "--name-IDs=1,2,4,6",
            ],
            check=True,
        )
        print("wrote", out)


if __name__ == "__main__":
    main()
