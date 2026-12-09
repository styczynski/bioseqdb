"""Embed the website's local typefaces when an SVG contains live text labels."""

import base64
from functools import lru_cache
from pathlib import Path
import re


FONTS = Path(__file__).resolve().parents[1] / "static" / "fonts"
FONT_STYLE = re.compile(r'<style id="bioseq-figure-type">.*?</style>\n?', re.S)
FAMILY = re.compile(r'(font-family=")([^"]+)(")|(font-family:\s*)([^;}"]+)')


@lru_cache(maxsize=2)
def embedded_face(family: str) -> str:
    """SVG images cannot fetch external fonts. Keep their labels self-contained."""
    filename = "modenine" if family == "ModeNine" else "type-light-sans"
    encoded = base64.b64encode((FONTS / f"{filename}.woff2").read_bytes()).decode("ascii")
    # ModeNine uses BBC display symbols in some ASCII punctuation positions.
    glyphs = "unicode-range:U+0020-005A,U+0061-007A;" if family == "ModeNine" else ""
    return (f"@font-face{{font-family:'{family}';"
            f"src:url(data:font/woff2;base64,{encoded}) format('woff2');{glyphs}}}")


def style_figure_text(content: str) -> str:
    if "<text" not in content:
        return content

    content = FONT_STYLE.sub("", content)
    families = set()

    def replace_family(match: re.Match) -> str:
        value = match[2] or match[5]
        mono = "mono" in value.lower() or "ModeNine" in value
        family = "ModeNine" if mono else "Type Light Sans"
        families.add(family)
        fallback = "monospace" if mono else "Arial, sans-serif"
        return (match[1] or match[4]) + f"'{family}', {fallback}" + (match[3] or "")

    content = FAMILY.sub(replace_family, content)
    if not families:
        families.add("Type Light Sans")
        content = re.sub(r"<svg\b", '<svg font-family="\'Type Light Sans\', Arial, sans-serif"', content, count=1)
    style = '<style id="bioseq-figure-type">' + "".join(embedded_face(f) for f in sorted(families)) + "</style>"
    return content.replace("</svg>", style + "\n</svg>", 1)
