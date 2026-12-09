#!/usr/bin/env python3
"""SVG paint references must survive both generated theme palettes."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from theme_palette import apply_theme_palette, theme_svg, tokenize_colors, variables_for, with_font_fallbacks


class SvgPaintReferences(unittest.TestCase):
    def test_mono_fallback_preserves_font_face_and_existing_lists(self):
        css = "@font-face{font-family:'IBM Plex Mono';src:url('../fonts/mono.woff2')}" \
              "a{font-family:'IBM Plex Mono';font-size:12px}" \
              "code{font-family:'IBM Plex Mono',monospace}"
        expected = css.replace("a{font-family:'IBM Plex Mono';", "a{font-family:'IBM Plex Mono',monospace;")
        self.assertEqual(with_font_fallbacks(css), expected)
        self.assertEqual(with_font_fallbacks(expected), expected)

    def test_fragment_urls_are_not_colors(self):
        css = 'fill:url(#fade-x);stroke:url("#abc");color:#46b8de'
        themed = tokenize_colors(css)
        self.assertIn('fill:url(#fade-x)', themed)
        self.assertIn('stroke:url("#abc")', themed)
        self.assertIn('color:var(--theme-46b8de, #46b8de)', themed)
        self.assertEqual(set(variables_for(themed)), {'--theme-46b8de'})

    def test_svg_mask_and_gradient_references_survive_regeneration(self):
        svg = '<svg><defs><linearGradient id="fade-x"><stop stop-color="#ffffff"/></linearGradient></defs><rect fill="url(#fade-x)" stroke="#46b8de"/></svg>'
        themed = theme_svg(svg)
        self.assertIn('fill="url(#fade-x)"', themed)
        self.assertNotIn('--theme-ffaadd', themed)
        self.assertEqual(theme_svg(themed), themed)

    def test_accented_svg_labels_share_hue_with_unfiltered_marks(self):
        svg = ('<svg><g fill="#74c8a8"><text>Inherited label</text>'
               '<path d="M0 0h8"/></g><text style="fill: #f4894f">Direct label</text>'
               '<text fill="#eef4f9">Neutral label</text></svg>')
        themed = theme_svg(svg)
        self.assertIn('[fill="var(--theme-74c8a8, #74c8a8)"]', themed)
        self.assertIn('[style*="fill: var(--theme-f4894f, #f4894f)"]', themed)
        self.assertNotIn('[fill="var(--theme-eef4f9, #eef4f9)"]', themed)
        self.assertIn('<path d="M0 0h8"/>', themed)
        self.assertEqual(theme_svg(themed), themed)

    def test_explicit_scientific_palette_survives_regeneration(self):
        svg = ('<svg data-bioseq-palette="explicit">'
               '<style id="bioseq-light-palette">@media(prefers-color-scheme:light)'
               '{:root{--theme-223a4f:#e1eaf2;}}</style>'
               '<path style="fill:var(--theme-223a4f, #223a4f)"/></svg>')
        self.assertEqual(theme_svg(svg), svg)
        self.assertEqual(theme_svg(theme_svg(svg)), svg)

    def test_authored_qa_palette_is_not_converted_a_second_time(self):
        authored = '.qa-page{--qa-ink:#eef4f9;--qa-surface:#0e2337}\nhtml[data-theme="light"] .qa-page{--qa-ink:#173247;--qa-surface:#fff}\n'
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            css = root / 'static/css/qa.css'
            css.parent.mkdir(parents=True)
            css.write_text(authored)
            apply_theme_palette(root)
            apply_theme_palette(root)
            self.assertEqual(css.read_text(), authored)


if __name__ == '__main__':
    unittest.main()
