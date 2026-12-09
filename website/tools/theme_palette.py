#!/usr/bin/env python3
"""Apply the BioseqDB light palette to imported CSS, runtime paints and SVGs."""
from __future__ import annotations

import argparse
import colorsys
import re
import shutil
import tempfile
from pathlib import Path

from figure_typography import style_figure_text


WEBSITE = Path(__file__).resolve().parents[1]
COLOR = r"#[0-9a-fA-F]{8}\b|#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{4}\b|#[0-9a-fA-F]{3}\b|rgba?\(\s*[\d.]+\s*,\s*[\d.]+\s*,\s*[\d.]+(?:\s*,\s*[\d.]+)?\s*\)"
COLOR_RE = re.compile(COLOR)
TOKEN_RE = re.compile(r"url\([^)]*\)|var\(--theme-[\w-]+,\s*(?:" + COLOR + r")\)|" + COLOR)
PAINT_ATTRIBUTE = re.compile(r"(?P<head>\b(?:fill|stroke|stop-color|flood-color|style)\s*=\s*)(?P<quote>[\"'])(?P<value>.*?)(?P=quote)", re.S)
SVG_THEME_RE = re.compile(r"\n?<style id=[\"']bioseq-light-palette[\"']>.*?</style>\n?", re.S)

# Drawings, interactive components and interface chrome share these swatches.
BRAND = {
    "lime": "#91fe04", "mint": "#01f17e", "purple": "#be21fb",
    "violet": "#9300ff", "orange": "#ff4b00", "blue": "#0100ff",
    "azure": "#1e69f6", "rule": "#d7d7d7", "paper": "#ffffff", "ink": "#171717",
}

# The imported dark artwork uses navy values for surfaces and pale steel for
# copy. Map those roles independently from the saturated category colors.
NEUTRALS = {
    "000000": "#171717", "ffffff": "#171717", "071320": "#ffffff",
    "0a1826": "#ffffff", "0a1929": "#ffffff", "0e2337": "#ffffff",
    "20364a": "#d7d7d7", "28425b": "#bcbcbc", "344b5e": "#999999",
}


def components(value: str) -> tuple[int, int, int, float]:
    if value.startswith("#"):
        raw = value[1:]
        if len(raw) in (3, 4):
            raw = "".join(c * 2 for c in raw)
        rgb = tuple(int(raw[i:i + 2], 16) for i in (0, 2, 4))
        return (*rgb, int(raw[6:], 16) / 255 if len(raw) == 8 else 1.)
    values = [float(x.strip()) for x in value[value.index("(") + 1:-1].split(",")]
    return (round(values[0]), round(values[1]), round(values[2]), values[3] if len(values) == 4 else 1.)


def token_name(value: str) -> str:
    r, g, b, a = components(value)
    key = f"{r:02x}{g:02x}{b:02x}"
    if a != 1:
        key += "-a" + format(a, ".5g").replace(".", "_")
    return "--theme-" + key


def blend(start: str, end: str, fraction: float) -> str:
    channels = [round(a + (b - a) * fraction)
                for a, b in zip(components(start)[:3], components(end)[:3])]
    return "#" + "".join(f"{channel:02x}" for channel in channels)


def light_color(value: str, *, figure: bool = False) -> str:
    r, g, b, alpha = components(value)
    key = f"{r:02x}{g:02x}{b:02x}"
    rgb = "#" + key
    hue, lightness, saturation = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
    if key in NEUTRALS:
        paint = NEUTRALS[key]
    elif rgb in BRAND.values():
        paint = rgb
    elif max(r, g, b) < 96:
        # Keep distinct surface levels and pale shading on component panels.
        paint = blend(BRAND["paper"], BRAND["rule"], min(1., lightness * 3.2))
    elif max(r, g, b) - min(r, g, b) < 65 and (saturation < .22 or .48 < hue < .72):
        paint = blend(BRAND["ink"], "#666666", max(0., 1. - lightness) * 1.45)
    else:
        if hue < .115 or hue >= .94:
            accent = "orange"
        elif hue < .23:
            accent = "lime"
        elif hue < .49:
            accent = "mint"
        elif hue < .69:
            accent = "azure"
        elif hue < .82:
            accent = "violet"
        else:
            accent = "purple"
        # Solid UI accent tokens also serve as text on white. Thin borders,
        # transparent fills and chart marks use the full-strength swatch.
        shade = {"orange": .32, "lime": .57, "mint": .55, "azure": .15,
                 "violet": .12, "purple": .25}[accent]
        paint = BRAND[accent] if figure or alpha < 1 else blend(BRAND[accent], BRAND["ink"], shade)
    if (r, g, b) == (0, 0, 0) and alpha < 1:
        alpha *= .23
    if alpha == 1:
        return paint
    rr, gg, bb = components(paint)[:3]
    return f"rgba({rr},{gg},{bb},{alpha:.5g})"


def tokenize_colors(content: str) -> str:
    def replace(match: re.Match[str]) -> str:
        value = match.group()
        if value.startswith(("var(", "url(")):
            return value
        return f"var({token_name(value)}, {value})"
    return TOKEN_RE.sub(replace, content)


def tokenize_html(content: str) -> str:
    return PAINT_ATTRIBUTE.sub(lambda m: m['head'] + m['quote'] + tokenize_colors(m['value']) + m['quote'], content)


def label_contrast_rules(content: str, palette: dict[str, str]) -> str:
    """Shade bright category labels while leaving chart marks and neutrals alone."""
    if "<text" not in content:
        return ""
    # Labels can share a paint with their enclosing group or declare a fill
    # directly, including Matplotlib's inline style declarations. Translate
    # those declarations into an inherited text-only effect in the same order.
    brightness = {
        BRAND["lime"]: ".44", BRAND["mint"]: ".47", BRAND["orange"]: ".69",
        BRAND["azure"]: ".80", BRAND["purple"]: ".77",
    }
    selectors: dict[str, set[str]] = {}
    for tag in re.findall(r"<(?:svg|g|a|text|tspan)\b[^>]*>", content):
        for attr in PAINT_ATTRIBUTE.finditer(tag):
            name = attr["head"].split("=")[0].strip()
            value = attr["value"]
            if name == "fill":
                paint = value
                selector = f'[fill="{paint}"]:not([style*="fill:"])'
            elif name == "style":
                inline_fill = re.search(r"(?:^|;)\s*(fill:\s*([^;]+))", value)
                if not inline_fill:
                    continue
                paint = inline_fill[2].strip()
                selector = f'[style*="{inline_fill[1]}"]'
            else:
                continue
            token = re.fullmatch(r"var\((--theme-[\w-]+),\s*[^)]+\)", paint)
            shade = brightness.get(palette.get(token[1], "")) if token else None
            if shade:
                selectors.setdefault(shade, set()).add(selector)
    if not selectors:
        return ""
    rules = ['[fill],[style*="fill:"]{--label-filter:none}']
    for shade, matches in sorted(selectors.items()):
        rules.append(",".join(sorted(matches)) + "{--label-filter:brightness(" + shade + ")}")
    # Apply once to each run of text, including multiline labels with tspans.
    rules.append("text:not(:has(tspan)),tspan:not(:has(tspan)){filter:var(--label-filter,none)}")
    return "".join(rules)


def theme_svg(content: str) -> str:
    content = style_figure_text(content)
    # Scientific colormaps have continuous palettes authored by their
    # renderer. Generic hue mapping can create false bands in numeric scales.
    if re.search(r'<svg\b[^>]*\bdata-bioseq-palette=["\']explicit["\']', content):
        return content
    content = SVG_THEME_RE.sub("\n", content)
    themed = tokenize_html(content)
    # Matplotlib includes embedded paint rules as well as presentation attrs.
    themed = re.sub(r"(<style\b[^>]*>)(.*?)(</style>)", lambda m: m[1] + tokenize_colors(m[2]) + m[3], themed, flags=re.S)
    variables = variables_for(themed, figure=True)
    if not variables:
        return themed
    declarations = "".join(f"{key}:{value};" for key, value in variables.items())
    label_paint = label_contrast_rules(themed, variables)
    style = ('<style id="bioseq-light-palette">:root{color-scheme:only light;'
             + declarations + "}" + label_paint + "</style>\n")
    return re.sub(r"(<svg\b[^>]*>)\s*", lambda m: m[1] + "\n" + style, themed, count=1)


def variables_for(content: str, *, figure: bool = False) -> dict[str, str]:
    # A fragment identifier such as #fade-x is an SVG paint-server reference,
    # not the four-digit hex color #fade. Preserve these URLs in both passes.
    values = [COLOR_RE.search(m.group()).group() for m in TOKEN_RE.finditer(content)
              if not m.group().startswith("url(")]
    return dict(sorted({token_name(value): light_color(value, figure=figure) for value in values}.items()))


def with_font_fallbacks(content: str) -> str:
    """Keep mono labels monospaced before local font files arrive.

    The export omits fallback families, which makes browsers use a proportional
    default while downloading Plex Mono. Preserve single-name @font-face
    declarations; fallback lists belong only on elements using those faces.
    """
    tokens = re.compile(r"@font-face\s*\{[^{}]*\}|font-family\s*:\s*(['\"])IBM Plex Mono\1(?=\s*[;}])", re.I)
    return tokens.sub(lambda match: match.group() if match.group().lower().startswith("@font-face")
                      else match.group() + ",monospace", content)


def apply_theme_palette(website_root: Path = WEBSITE, *, include_shared_header: bool = True) -> list[Path]:
    """Apply after translating the design exports; safe to run repeatedly."""
    # Only imported design styles use automatic color translation. New styles
    # are authored directly in the site palette.
    imported_styles = (
        "benchmarks-design", "code-theme", "docs-design", "landing-badges",
        "landing-design", "project-benchmarks", "project-content", "responsive",
        "site", "site-controls", "site-header",
    )
    paths = [website_root / "static/css" / f"{name}.css" for name in imported_styles]
    scripts = ("landing-design.mjs", "docs-design.mjs", "benchmarks-design.mjs", "project-benchmark-component.mjs", "main.js")
    if include_shared_header:
        scripts += ("site-header.mjs",)
    paths += [website_root / "static/js" / name for name in scripts]
    paths += sorted((website_root / "templates").glob("*.html.j2"))
    paths += sorted((website_root / "static/figures").rglob("*.svg"))
    paths = [p for p in paths if p.is_file()]
    changed = []
    palettes = {}
    for path in paths:
        original = path.read_text()
        if path.suffix == ".svg":
            result = theme_svg(original)
        elif path.name.endswith(".html.j2"):
            result = tokenize_html(original)
        else:
            result = tokenize_colors(with_font_fallbacks(original) if path.suffix == ".css" else original)
        if path.suffix != ".svg":
            palettes.update(variables_for(result))
        if original != result:
            path.write_text(result)
            changed.append(path)
    target = website_root / "static/css/theme.css"
    target.parent.mkdir(parents=True, exist_ok=True)
    # Component refinements are kept separate from generated color tokens.
    refinements = WEBSITE / "tools/theme_refinements.css"
    result = "/* Generated light palette for imported design components. */\n"
    result += ':root {\n  color-scheme: only light;\n'
    result += "".join(f"  --brand-{name}: {color};\n" for name, color in BRAND.items())
    result += "".join(f"  {key}: {value};\n" for key, value in sorted(palettes.items()))
    result += "}\n\n" + refinements.read_text()
    if not target.exists() or target.read_text() != result:
        target.write_text(result)
        changed.append(target)
    return changed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--website-root", type=Path, default=WEBSITE)
    parser.add_argument("--skip-shared-header", action="store_true")
    parser.add_argument("--check", action="store_true", help="Validate generated palette without changing source files")
    args = parser.parse_args()
    if args.check:
        with tempfile.TemporaryDirectory(prefix="bioseq-theme-check-") as temporary:
            checked = Path(temporary)
            for relative in ("static/css", "static/js", "static/figures", "templates"):
                source = args.website_root / relative
                if source.exists():
                    shutil.copytree(source, checked / relative)
            changes = apply_theme_palette(checked, include_shared_header=not args.skip_shared_header)
            if changes:
                raise SystemExit("Theme palette drift: " + ", ".join(p.relative_to(checked).as_posix() for p in changes))
        print("Theme palette: PASS (color tokens, adaptive figures and refinements match)")
    else:
        changes = apply_theme_palette(args.website_root, include_shared_header=not args.skip_shared_header)
        print(f"Theme palette: updated {len(changes)} files")
