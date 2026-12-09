#!/usr/bin/env python3
"""Refresh benchmark component assets and copy shared media from the reference export.

Page templates and landing/documentation styles are authored in templates/ and
static/css/. Regeneration never replaces those files.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
WEBSITE = ROOT / "website"
DESIGN_SOURCE = WEBSITE / "design_source"
CANONICAL = DESIGN_SOURCE

SOURCE_FILES = (
    "index.html",
    "docs.html",
    "benchmarks.html",
    "bench-loader.js",
    "benchmarks-manifest.json",
    "support.js",
    "assets/bioseq-mark.svg",
    "assets/social-card.svg",
    "assets/logos/bytedance.png",
    "assets/logos/ef.png",
    "assets/logos/goldman.png",
    "assets/logos/google.png",
    "assets/logos/sumo.png",
    "uploads/small_vid.mp4",
    "uploads/vials.mp4",
)

STATIC_COPIES = (
    ("assets/bioseq-mark.svg", "bioseq-mark.svg"),
    ("assets/bioseq-mark.svg", "favicon.svg"),
    ("assets/logos/bytedance.png", "logos/bytedance.png"),
    ("assets/logos/ef.png", "logos/ef.png"),
    ("assets/logos/goldman.png", "logos/goldman.png"),
    ("assets/logos/google.png", "logos/google.png"),
    ("assets/logos/sumo.png", "logos/sumo.png"),
    ("uploads/small_vid.mp4", "media/small_vid.mp4"),
    ("uploads/vials.mp4", "media/vials.mp4"),
    ("bench-loader.js", "js/bench-loader.js"),
    ("benchmarks-manifest.json", "benchmarks-manifest.json"),
)

OBSOLETE_STATIC = (
    "project-benchmark-template.html",
    "licenses/LICENSE-Prism-MIT.txt",
    "media/cinematic_band.mp4",
    "media/sequence_column_type.png",
)


def copy_if_changed(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and source.read_bytes() == target.read_bytes():
        return
    shutil.copyfile(source, target)


def sync_sources() -> None:
    """Copy only files referenced by the three exports; remove stale export junk."""
    if (not (CANONICAL / "index.html").is_file()
            or not (CANONICAL / "docs.html").is_file()
            or not (CANONICAL / "benchmarks.html").is_file()):
        raise RuntimeError(f"canonical website design is missing at {CANONICAL}")

    allowed = {Path(relative) for relative in SOURCE_FILES}
    DESIGN_SOURCE.mkdir(parents=True, exist_ok=True)
    for relative in SOURCE_FILES:
        copy_if_changed(CANONICAL / relative, DESIGN_SOURCE / relative)

    # The target is fixed, resolved, and confined to website/design_source.
    # Unreferenced screenshots, duplicate videos and raw logo uploads are
    # prototype artefacts and are deliberately not mirrored. support.js remains
    # as an auditable supplied source but is not published into the static bundle.
    for path in sorted(DESIGN_SOURCE.rglob("*"), reverse=True):
        if path.is_file() and path.relative_to(DESIGN_SOURCE) not in allowed:
            path.unlink()
        elif path.is_dir():
            try:
                path.rmdir()
            except OSError:
                pass

    for source_relative, static_relative in STATIC_COPIES:
        copy_if_changed(CANONICAL / source_relative, WEBSITE / "static" / static_relative)
    for relative in OBSOLETE_STATIC:
        path = WEBSITE / "static" / relative
        if path.is_file():
            path.unlink()


def global_css(source: str) -> str:
    match = re.search(r"<helmet>.*?<style>\s*(.*?)\s*</style>.*?</helmet>", source, re.S)
    if not match:
        raise RuntimeError("canonical design has no helmet style block")
    return match.group(1).strip()


def root_markup(source: str, label: str) -> str:
    start = source.index(f'<div data-screen-label="{label}"')
    end = source.index("</x-dc>", start)
    return source[start:end].strip()


def add_class(attributes: str, class_name: str) -> str:
    class_match = re.search(r'\bclass="([^"]*)"', attributes)
    if class_match:
        classes = f"{class_match.group(1)} {class_name}".strip()
        return attributes[: class_match.start()] + f'class="{classes}"' + attributes[class_match.end() :]
    return f'{attributes} class="{class_name}"'


@dataclass
class StyleCatalog:
    prefix: str
    page_class: str
    styles: OrderedDict[str, str]
    hovers: OrderedDict[str, str]

    def style_class(self, declaration: str) -> str:
        try:
            return self.styles[declaration]
        except KeyError as error:
            raise RuntimeError(f"design declaration was not catalogued: {declaration}") from error

    def css(self) -> str:
        rules = [
            f".{self.page_class} .{name}{{{declaration}}}"
            for declaration, name in self.styles.items()
        ]
        rules.extend(
            f".{self.page_class} .{name}:hover{{{declaration}}}"
            for declaration, name in self.hovers.items()
        )
        return "\n".join(rules)


def externalize_benchmark_styles(markup: str) -> tuple[str, StyleCatalog]:
    """Externalise the benchmark export while retaining runtime style bindings.

    The supplied component has a small set of style values derived from report
    state. Static declarations stay byte-for-byte in the generated stylesheet;
    dynamic declarations move to inert ``data-bench-style`` bindings and the
    trusted external module applies only those individual CSS properties.
    """
    catalog = StyleCatalog("bd-", "benchmarks-design-page", OrderedDict(), OrderedDict())

    def replace_tag(match: re.Match[str]) -> str:
        tag = match.group(0)
        if tag.startswith("<!--") or tag.startswith("</") or tag.startswith("<!"):
            return tag
        attributes = tag[:-1]
        closing = ">"
        if attributes.endswith("/"):
            attributes = attributes[:-1]
            closing = "/>"

        style_match = re.search(r'\sstyle="([^"]*)"', attributes)
        if style_match:
            declaration = style_match.group(1)
            static_parts = []
            dynamic_parts = []
            for part in declaration.split(";"):
                if "[[" in part:
                    dynamic_parts.append(part)
                elif part:
                    static_parts.append(part)
            attributes = re.sub(r'\sstyle="[^"]*"', "", attributes, count=1)
            if static_parts:
                static_declaration = ";".join(static_parts)
                class_name = catalog.styles.setdefault(
                    static_declaration, f"bd-s{len(catalog.styles) + 1:04d}"
                )
                attributes = add_class(attributes, class_name)
            if dynamic_parts:
                attributes += f' data-bench-style="{";".join(dynamic_parts)}"'

        hover_match = re.search(r'\sstyle-hover="([^"]*)"', attributes)
        if hover_match:
            declaration = hover_match.group(1)
            class_name = catalog.hovers.setdefault(
                declaration, f"bd-h{len(catalog.hovers) + 1:03d}"
            )
            attributes = re.sub(r'\sstyle-hover="[^"]*"', "", attributes, count=1)
            attributes = add_class(attributes, class_name)
        return attributes + closing

    translated = re.sub(r"<!--.*?-->|</?[^<>]+>", replace_tag, markup, flags=re.S)
    return translated, catalog


def unwrap_benchmark_controls(markup: str) -> str:
    """Move each sc-if/sc-for contract onto its single semantic child.

    Repeating the actual option/tr/tbody/td element keeps the generated source
    valid in HTML's select and table insertion modes; wrapper custom elements or
    nested template elements would be foster-parented by a conforming parser.
    """
    while "<sc-if" in markup or "<sc-for" in markup:
        candidates = {
            "sc-if": markup.rfind("<sc-if"),
            "sc-for": markup.rfind("<sc-for"),
        }
        tag, start = max(candidates.items(), key=lambda item: item[1])
        if start < 0:
            break
        opening_end = markup.find(">", start)
        closing = f"</{tag}>"
        closing_start = markup.find(closing, opening_end + 1)
        if opening_end < 0 or closing_start < 0:
            raise RuntimeError(f"unbalanced benchmark <{tag}> control")
        opening = markup[start:opening_end + 1]
        body = markup[opening_end + 1:closing_start]

        leading = len(body) - len(body.lstrip())
        root_start = leading
        root_match = re.match(r"<([a-zA-Z][a-zA-Z0-9-]*)\b[^>]*>", body[root_start:])
        if not root_match:
            raise RuntimeError(f"benchmark <{tag}> has no semantic root element")
        root_tag = root_match.group(1)
        _, root_end = element_span(body, root_start, root_tag)
        if body[root_end:].strip():
            raise RuntimeError(f"benchmark <{tag}> must contain one semantic root element")

        if tag == "sc-if":
            value = re.search(r'value="\[\[\s*([^\]]+?)\s*\]\]"', opening)
            if not value:
                raise RuntimeError("benchmark sc-if has no value binding")
            data_attributes = f' data-bench-if="{value.group(1)}"'
        else:
            values = re.search(r'list="\[\[\s*([^\]]+?)\s*\]\]"', opening)
            alias = re.search(r'as="([^"]+)"', opening)
            if not values or not alias:
                raise RuntimeError("benchmark sc-for has no list/alias binding")
            data_attributes = (
                f' data-bench-for="{values.group(1)}"'
                f' data-bench-as="{alias.group(1)}"'
            )

        root_open_end = body.find(">", root_start)
        translated_body = (
            body[:root_open_end]
            + data_attributes
            + body[root_open_end:]
        )
        markup = (
            markup[:start]
            + translated_body
            + markup[closing_start + len(closing):]
        )
    return markup


def prepare_benchmark_markup(source: str) -> tuple[str, StyleCatalog]:
    """Translate the supplied benchmark component shell without redesigning it."""
    markup = root_markup(source, "BioseqDB benchmarks")

    # Keep Design Component expressions inert for Jinja and resolve them in the
    # external benchmark runtime after real report JSON has loaded.
    markup = markup.replace("{{", "[[").replace("}}", "]]")

    route_replacements = {
        'href="Bioseq.dc.html#': 'href="{{ site.base_path }}#',
        'href="Bioseq.dc.html"': 'href="{{ site.base_path }}"',
        'href="Bioseq Docs.dc.html#installation"': 'href="{{ nav.documentation }}"',
        'href="Bioseq Docs.dc.html#quickstart"': 'href="{{ nav.tutorials }}"',
        'href="Bioseq Docs.dc.html#api-sql"': 'href="{{ nav.reference }}"',
        'href="Bioseq Docs.dc.html#api-cpp"': 'href="{{ nav.reference }}"',
        'href="Bioseq Docs.dc.html"':
            'href="{{ site.base_path }}{{ site.version }}/"',
    }
    for old, new in route_replacements.items():
        markup = markup.replace(old, new)
    markup = markup.replace("<main style=", '<main id="benchmark-main" style=', 1)
    markup = markup.replace(
        '<a href="#" style="font-size:14px;color:#f2f7fb">Benchmarks</a>',
        '<a href="{{ site.base_path }}benchmarks/" '
        'style="font-size:14px;color:#f2f7fb">Benchmarks</a>',
        1,
    )
    markup = re.sub(
        r'<a aria-disabled="true" title="Under development"([^>]*)>GitHub</a>',
        r'<a href="{{ site.repository_url }}" rel="noreferrer"\1>GitHub</a>',
        markup,
    )
    markup = markup.replace(
        '<a href="#" style="font-size:13.5px;color:#063a45;font-weight:500" '
        'style-hover="color:#00252e">License (MIT)</a>',
        '<a href="{{ site.repository_url }}/blob/main/LICENSE" rel="noreferrer" '
        'style="font-size:13.5px;color:#063a45;font-weight:500" '
        'style-hover="color:#00252e">License (MIT)</a>',
        1,
    )
    markup = markup.replace(
        '<a href="#" style="font-size:13.5px;color:#063a45;font-weight:500" '
        'style-hover="color:#00252e">Privacy</a>',
        '<a href="{{ site.versions_page_url }}" '
        'style="font-size:13.5px;color:#063a45;font-weight:500" '
        'style-hover="color:#00252e">Versions</a>',
        1,
    )
    markup = markup.replace(
        '<span style="font-family:\'IBM Plex Mono\';font-size:12.5px;color:#063540;'
        'background:rgba(255,255,255,0.28);border-radius:7px;padding:6px 10px;'
        'width:max-content">Alpha &middot; Aug 2027</span>',
        '<span style="font-family:\'IBM Plex Mono\';font-size:12.5px;color:#063540;'
        'background:rgba(255,255,255,0.28);border-radius:7px;padding:6px 10px;'
        'width:max-content">{{ site.status_label }} &middot; {{ site.version }}</span>',
        1,
    )
    markup = markup.replace(
        '<span style="font-family:\'IBM Plex Sans\';font-size:13.5px;color:#053039;'
        'font-weight:500">&copy; 2027 BioseqDB &mdash; an independent '
        'open-source project.</span>',
        '<span style="font-family:\'IBM Plex Sans\';font-size:13.5px;color:#053039;'
        'font-weight:500">&copy; {{ site.copyright_year }} '
        '{{ site.copyright_holder }}</span>',
        1,
    )
    markup = markup.replace('>CI artifacts', '>Published results')
    markup = markup.replace('Discovered from the manifest — new reports appear here with no site change.', 'Benchmarking and performance evaluation.')
    markup = markup.replace('Every number on this page is read straight from the bench_framework artifacts published by CI — nothing is transcribed by hand.', 'Benchmarking and performance evaluation')
    markup = markup.replace('hover any cell for the full distribution', 'hover or focus a cell for timings and the baseline comparison')
    markup = markup.replace('The CI manifest returned nothing usable.', 'The published result data could not be loaded.')
    markup = markup.replace('<div style="position:fixed;z-index:200;pointer-events:none;width:352px;', '<div data-benchmark-tip role="tooltip" style="position:fixed;z-index:200;pointer-events:none;width:352px;')
    markup = asset_paths(markup)

    event_names = {
        "onClick": "click",
        "onChange": "change",
        "onMouseEnter": "mouseenter",
        "onMouseLeave": "mouseleave",
    }
    for authored, event in event_names.items():
        markup = re.sub(
            rf'\s{authored}="\[\[\s*([^\]]+?)\s*\]\]"',
            rf' data-bench-{event}="\1"',
            markup,
        )
    markup = markup.replace(
        'data-bench-click="it.onClick" href="#"',
        'data-bench-click="it.onClick" href="#benchmark-main"',
    )
    markup = markup.replace(
        'data-bench-click="m.onOpen" href="#"',
        'data-bench-click="m.onOpen" href="#benchmark-main"',
    )
    markup = markup.replace(
        'data-bench-click="onTop" href="#"',
        'data-bench-click="onTop" href="#page-top"',
    )

    markup = unwrap_benchmark_controls(markup)
    markup, catalog = externalize_benchmark_styles(markup)

    forbidden = ("<sc-if", "<sc-for", " onClick=", " onChange=", " style=")
    if any(token in markup for token in forbidden):
        raise RuntimeError("untranslated benchmark Design Component marker")
    return markup, catalog


def asset_paths(markup: str) -> str:
    replacements = {
        'src="assets/bioseq-mark.svg"': 'src="{{ site.assets_base_url }}bioseq-mark.svg"',
        'src="assets/logos/': 'src="{{ site.assets_base_url }}logos/',
        'src="uploads/vials.mp4"': 'src="{{ site.assets_base_url }}media/vials.mp4"',
        'src="uploads/small_vid.mp4"': 'src="{{ site.assets_base_url }}media/small_vid.mp4"',
    }
    for old, new in replacements.items():
        markup = markup.replace(old, new)
    return markup


def element_span(markup: str, start: int, tag: str = "div") -> tuple[int, int]:
    """Return the balanced element span beginning at ``start`` (controlled HTML)."""
    token = re.compile(rf"</?{tag}\b[^>]*>", re.I)
    depth = 0
    for match in token.finditer(markup, start):
        if match.start() == start or depth:
            if match.group(0).startswith("</"):
                depth -= 1
                if depth == 0:
                    return start, match.end()
            else:
                depth += 1
    raise RuntimeError(f"unbalanced <{tag}> at offset {start}")


def benchmark_component_source(source: str) -> str:
    """Extract the supplied logic with asset and accessible-tooltip adapters."""
    match = re.search(
        r'<script type="text/x-dc"[^>]*>\s*'
        r'(class Component extends DCLogic \{.*?\n\})\s*</script>',
        source,
        re.S,
    )
    if not match:
        raise RuntimeError("canonical benchmark design has no Component logic")
    component = match.group(1)
    old_import = "this.lib = await import(new URL('bench-loader.js', location.href).href);"
    if component.count(old_import) != 1:
        raise RuntimeError("benchmark loader import seam changed")
    component = component.replace(old_import, "this.lib = await import(this.props.loaderUrl);")
    old_show = "  showTip(e, payload) {\n    const r = e.currentTarget.getBoundingClientRect();"
    new_show = """  showTip(e, payload) {
    // Scrolling or resizing can enter/leave cells without moving the pointer.
    // Keep a keyboard tooltip until an actual pointer movement takes ownership.
    if (e.type === 'mousemove') {
      if ((!e.movementX && !e.movementY) || this.tipTarget === e.currentTarget) return;
    } else if (e.type === 'mouseenter' && this.tipTarget === document.activeElement) {
      return;
    }
    this.tipTarget = e.currentTarget;
    const r = e.currentTarget.getBoundingClientRect();"""
    old_hide = "  hideTip = () => { if (this.state.tip) this.setState({ tip: null }); };"
    new_hide = """  hideTip = (event) => {
    if (event && this.tipTarget) {
      if (event.currentTarget !== this.tipTarget) return;
      if (event.type === 'mouseleave' && document.activeElement === this.tipTarget) return;
    }
    this.tipTarget = null;
    if (this.state.tip) this.setState({ tip: null });
  };"""
    if component.count(old_show) != 1 or component.count(old_hide) != 1:
        raise RuntimeError("benchmark tooltip interaction seam changed")
    component = component.replace(old_show, new_show).replace(old_hide, new_hide)
    # Hover/focus updates replace only the tooltip. Reusing renderVals() there
    # also rebuilt every comparison row and its handlers on each pointer move.
    tip_values = re.search(r"^      tipX:.*?^      tipHasHist:[^\n]*\n", component, re.M | re.S)
    tip_local = "    const tip = st.tip;\n"
    render_signature = "  renderVals() {\n"
    if not tip_values or component.count(tip_local) != 1 or component.count(render_signature) != 1:
        raise RuntimeError("benchmark tooltip value seam changed")
    bindings = tip_values.group(0)
    component = component.replace(bindings, "      ...this.renderTipVals(),\n", 1)
    component = component.replace(tip_local, "", 1)
    tip_method = (
        "  renderTipVals() {\n"
        "    const tip = this.state.tip;\n"
        "    return {\n" + bindings + "    };\n"
        "  }\n\n"
    )
    return component.replace(render_signature, tip_method + render_signature, 1)


def validate_benchmark_manifest(source: str) -> None:
    """Require same-origin build data or an explicit public raw HTTPS source."""
    document = json.loads(source)
    sources = document.get("sources") if isinstance(document, dict) else None
    if not isinstance(sources, list) or not sources:
        raise RuntimeError("benchmark manifest must contain a non-empty sources array")
    allowed_prefixes = ("https://raw.githubusercontent.com/",)
    for url in sources:
        if not isinstance(url, str):
            raise RuntimeError(f"benchmark source is not a URL string: {url!r}")
        same_origin = re.fullmatch(
            r"benchmark-data/[a-z0-9][a-z0-9_.-]*\.json", url) is not None
        public_raw = url.startswith(allowed_prefixes)
        if not same_origin and not public_raw:
            raise RuntimeError(
                f"benchmark source is not same-origin data or public raw HTTPS: {url!r}")
        if public_raw and "/blob/" in url:
            raise RuntimeError(f"benchmark source is a GitHub blob HTML URL: {url}")


BENCHMARK_RUNTIME_PREFIX = r'''/**
 * Production runtime for the supplied BioseqDB benchmark design.
 *
 * The Component class below is copied from design_source/benchmarks.html. This
 * small adapter replaces only the prototype renderer: it expands the copied
 * sc-if/sc-for surface, binds events without inline handlers, and writes text
 * through DOM text nodes so report JSON never becomes executable markup.
 */

import { adaptProjectComponent } from "./project-benchmark-component.mjs";

const bindingPattern = /\[\[\s*([^\]]+?)\s*\]\]/g;
const allowedStyleProperties = new Set([
  "background", "border", "border-color", "border-left", "box-shadow", "color",
  "height", "left", "opacity", "top", "transform",
]);

function valueAt(scope, expression) {
  const path = expression.trim();
  if (path === "true") return true;
  if (path === "false") return false;
  let value = scope;
  for (const part of path.split(".")) {
    if (value == null || !Object.prototype.hasOwnProperty.call(value, part)) {
      return undefined;
    }
    value = value[part];
  }
  return value;
}

function interpolate(value, scope) {
  return value.replace(bindingPattern, (_match, expression) => {
    const resolved = valueAt(scope, expression);
    return resolved == null ? "" : String(resolved);
  });
}

function applyDynamicStyles(element, template, scope) {
  for (const declaration of template.split(";")) {
    if (!declaration) continue;
    const separator = declaration.indexOf(":");
    if (separator <= 0) continue;
    const property = declaration.slice(0, separator).trim();
    const value = interpolate(declaration.slice(separator + 1), scope).trim();
    if (!allowedStyleProperties.has(property)) {
      throw new Error(`unsupported benchmark style binding: ${property}`);
    }
    if (/[;{}]|url\s*\(|expression\s*\(/i.test(value)) {
      throw new Error(`unsafe benchmark style value for ${property}`);
    }
    element.style.setProperty(property, value);
  }
}

function bindNode(node, scope) {
  if (node.nodeType === Node.TEXT_NODE) {
    node.nodeValue = interpolate(node.nodeValue || "", scope);
    return;
  }
  if (node.nodeType === Node.DOCUMENT_FRAGMENT_NODE) {
    for (const child of [...node.childNodes]) bindNode(child, scope);
    return;
  }
  if (!(node instanceof Element)) return;

  if (node.dataset.benchIf) {
    if (!valueAt(scope, node.dataset.benchIf)) {
      node.remove();
      return;
    }
    node.removeAttribute("data-bench-if");
  }
  if (node.dataset.benchFor) {
    const fragment = document.createDocumentFragment();
    const values = valueAt(scope, node.dataset.benchFor);
    for (const item of Array.isArray(values) ? values : []) {
      const clone = node.cloneNode(true);
      clone.removeAttribute("data-bench-for");
      clone.removeAttribute("data-bench-as");
      bindNode(clone, { ...scope, [node.dataset.benchAs]: item });
      fragment.append(clone);
    }
    node.replaceWith(fragment);
    return;
  }

  let boundValue;
  for (const attribute of [...node.attributes]) {
    if (attribute.name.startsWith("data-bench-")
        && ["click", "change", "mouseenter", "mouseleave"]
          .includes(attribute.name.slice("data-bench-".length))) {
      const eventName = attribute.name.slice("data-bench-".length);
      const handler = valueAt(scope, attribute.value);
      if (typeof handler === "function") {
        node.addEventListener(eventName, handler);
        if (eventName === "mouseenter") {
          node.tabIndex = 0;
          node.addEventListener("focus", handler);
          node.addEventListener("mousemove", handler);
          node.addEventListener("keydown", (event) => { if (event.key === "Escape") scope.onTipOut?.(); });
        }
        if (eventName === "mouseleave") node.addEventListener("blur", handler);
      }
      node.removeAttribute(attribute.name);
    } else if (attribute.name === "data-bench-style") {
      applyDynamicStyles(node, attribute.value, scope);
      node.removeAttribute(attribute.name);
    } else if (attribute.value.includes("[[")) {
      const value = interpolate(attribute.value, scope);
      node.setAttribute(attribute.name, value);
      if (attribute.name === "value") boundValue = value;
    }
  }
  for (const child of [...node.childNodes]) bindNode(child, scope);
  if (boundValue !== undefined && "value" in node) node.value = boundValue;
}

class DCLogic {
  props = {};
  tipTarget = null;

  dismissTipOnEscape = (event) => {
    if (event.key === "Escape" && this.root?.isConnected && this.state.tip) {
      this.tipTarget = null;
      this.setState({ tip: null });
    }
  };

  repositionTipOnResize = () => {
    if (!this.root?.isConnected || !this.state.tip || !this.tipTarget?.isConnected) return;
    const { x, y, ...payload } = this.state.tip;
    this.showTip({ type: "resize", currentTarget: this.tipTarget }, payload);
  };

  setState(update) {
    const patch = typeof update === "function" ? update(this.state) : update;
    this.state = { ...this.state, ...patch };
    if (Object.keys(patch).length === 1 && Object.hasOwn(patch, "tip")) this.renderTip();
    else this.render();
  }

  mount(root, template, props) {
    this.root = root;
    this.template = template;
    this.props = props;
    // Hover tooltips also need Escape when their trigger has no keyboard focus.
    document.addEventListener("keydown", this.dismissTipOnEscape);
    window.addEventListener("resize", this.repositionTipOnResize);
    this.render();
  }

  renderTip() {
    if (!this.root || !this.template) return;
    const source = this.template.content.querySelector("[data-benchmark-tip]");
    const current = this.root.querySelector("[data-benchmark-tip]");
    if (!source || !current) return;
    const tip = source.cloneNode(true);
    bindNode(tip, this.renderTipVals());
    current.replaceWith(tip);
    if (this.state.tip) requestAnimationFrame(() => {
      const box = tip.getBoundingClientRect();
      tip.style.top = `${Math.max(10, Math.min(box.top, innerHeight - box.height - 10))}px`;
    });
  }

  render() {
    if (!this.root || !this.template) return;
    const controls = [...this.root.querySelectorAll("select,button,a")];
    const active = controls.indexOf(document.activeElement);
    const fragment = this.template.content.cloneNode(true);
    bindNode(fragment, this.renderVals());
    this.root.replaceChildren(fragment);
    if (active >= 0) this.root.querySelectorAll("select,button,a")[active]?.focus({ preventScroll: true });
  }
}
'''


BENCHMARK_RUNTIME_SUFFIX = r'''

export const ProjectComponent = adaptProjectComponent(Component);
export { bindNode };
const root = document.querySelector("#benchmarks-app");
const template = document.querySelector("#benchmarks-app-template");
if (root instanceof HTMLElement && template instanceof HTMLTemplateElement) {
  const component = new ProjectComponent();
  component.mount(root, template, {
    loaderUrl: root.dataset.loaderUrl,
    manifestUrl: root.dataset.manifestUrl,
    defaultStat: "P50",
  });
  component.componentDidMount().catch((error) => {
    const message = document.createElement("p");
    message.className = "benchmark-runtime-error";
    message.textContent = `Benchmark data could not be loaded: ${error.message || error}`;
    root.replaceChildren(message);
  });
}
'''


def benchmark_runtime(source: str) -> str:
    return (
        BENCHMARK_RUNTIME_PREFIX.rstrip()
        + "\n\n"
        + benchmark_component_source(source).rstrip()
        + "\n"
        + BENCHMARK_RUNTIME_SUFFIX.lstrip()
    )


BENCHMARK_RUNTIME_CSS = r'''
.benchmarks-design-page{font-size:16px;line-height:normal}
.benchmarks-design-page [data-benchmark-tip]{max-height:calc(100vh - 20px);overflow:auto;overflow-wrap:anywhere}
.benchmarks-design-page [tabindex="0"]:focus-visible{outline:2px solid #46b8de;outline-offset:-2px}
.project-benchmark{margin:20px 0;min-width:0}
.project-benchmark table{margin:0;width:max-content;min-width:100%}
.project-benchmark .bd-s0061,.project-benchmark .bd-s0067{min-width:180px;max-width:230px;white-space:normal}
.project-benchmark .bd-s0062,.project-benchmark .bd-s0072{min-width:145px}
.project-benchmark .project-benchmark-b{margin-top:10px;padding-top:8px;border-top:1px solid rgba(255,255,255,.09)}
.project-benchmark .bd-s0059{max-width:100%;overscroll-behavior-x:contain}
.benchmarks-design-page .bd-s0061,.benchmarks-design-page .bd-s0067{width:220px;min-width:180px;max-width:250px;white-space:normal}
.benchmarks-design-page .bd-s0138{min-width:0;overflow-wrap:anywhere}
@media(max-width:640px){.benchmarks-design-page .bd-s0061,.benchmarks-design-page .bd-s0067{position:static;min-width:150px;max-width:180px}.benchmarks-design-page .bd-s0038{padding:24px 16px 60px}}
@media(max-width:640px){.project-benchmark.benchmarks-design-page .bd-s0060{min-width:0;width:max-content}.project-benchmark.benchmarks-design-page .bd-s0061,.project-benchmark.benchmarks-design-page .bd-s0067{width:130px;min-width:130px;max-width:130px;padding:10px 8px}.project-benchmark.benchmarks-design-page .bd-s0062,.project-benchmark.benchmarks-design-page .bd-s0072{width:140px;min-width:140px;max-width:140px;padding:10px 8px}.project-benchmark.benchmarks-design-page .bd-s0062,.project-benchmark.benchmarks-design-page .bd-s0063{white-space:normal;overflow-wrap:anywhere}.project-benchmark.benchmarks-design-page .bd-s0069{min-width:0;overflow-wrap:anywhere}}


.benchmarks-design-page .benchmark-skip-link{position:fixed;left:12px;top:-80px;z-index:260;padding:10px 14px;border-radius:8px;background:#f26522;color:#071320;font-family:'IBM Plex Mono';transition:top .15s}
.benchmarks-design-page .benchmark-skip-link:focus{top:10px}
.benchmarks-design-page .benchmark-runtime-error{max-width:620px;margin:40px auto;padding:22px;border:1px solid rgba(242,101,34,.3);border-radius:13px;background:rgba(242,101,34,.07);color:#ffd0b4;font-family:'IBM Plex Mono'}
'''.strip()

def benchmark_typography(css: str) -> str:
    """Map the reference export's three type roles to the website font stacks."""
    for family, token, fallback in (
        ("IBM Plex Sans", "sans", r"(?:,\s*system-ui)?(?:,\s*sans-serif)?"),
        ("IBM Plex Mono", "mono", r"(?:,\s*monospace)?"),
        ("Space Grotesk", "display", r"(?:,\s*sans-serif)?"),
    ):
        css = re.sub(r"'" + family + r"'" + fallback, "var(--font-" + token + ")", css)
    return css


def write_generated() -> None:
    (WEBSITE / "static" / "css").mkdir(parents=True, exist_ok=True)
    benchmark_source = (DESIGN_SOURCE / "benchmarks.html").read_text(encoding="utf-8")
    validate_benchmark_manifest(
        (DESIGN_SOURCE / "benchmarks-manifest.json").read_text(encoding="utf-8")
    )
    benchmarks, benchmark_catalog = prepare_benchmark_markup(benchmark_source)

    (WEBSITE / "static" / "css" / "benchmarks-design.css").write_text(
        benchmark_typography(global_css(benchmark_source) + "\n\n" + benchmark_catalog.css() + "\n\n"
                             + BENCHMARK_RUNTIME_CSS + "\n"),
        encoding="utf-8")
    (WEBSITE / "static" / "js" / "benchmarks-design.mjs").write_text(
        benchmark_runtime(benchmark_source).rstrip() + "\n",
        encoding="utf-8")

    # Inline chapter excerpts use the very same table and tooltip DOM/styles.
    table_start = benchmarks.index('<div class="bd-s0059">')
    table_begin, table_end = element_span(benchmarks, table_start)
    tip_start = benchmarks.index('<div data-benchmark-tip')
    tip_begin, tip_end = element_span(benchmarks, tip_start)
    excerpt = benchmarks[table_begin:table_end]
    cell_start = excerpt.index('<div class="bd-s0073"')
    cell_end = excerpt.index('\n                            </td>', cell_start)
    second = excerpt[cell_start:cell_end].replace('cell.text', 'cell.secondText').replace('cell.valueColor', 'cell.secondColor').replace('cell.arrow', 'cell.secondArrow').replace('cell.ratioText', 'cell.secondRatioText').replace('cell.chipColor', 'cell.secondChipColor')
    excerpt = excerpt[:cell_end] + '<div class="project-benchmark-b">' + second + '</div>' + excerpt[cell_end:]
    (WEBSITE / "static" / "project-benchmark-template.json").write_text(
        json.dumps({"html": excerpt + benchmarks[tip_begin:tip_end] + "\n"}, ensure_ascii=False) + "\n",
        encoding="utf-8")
    (WEBSITE / "static" / "css" / "project-benchmarks.css").write_text(benchmark_typography(benchmark_catalog.css() + "\n" + BENCHMARK_RUNTIME_CSS + "\n"), encoding="utf-8")

    # Benchmark declarations with runtime placeholders retain their complete
    # static projection in CSS and their complete dynamic projection in the
    # inert binding attribute; neither half is normalized or re-authored.
    benchmark_markup = root_markup(benchmark_source, "BioseqDB benchmarks")
    for declaration in re.findall(r'\sstyle="([^"]*)"', benchmark_markup):
        converted = declaration.replace("{{", "[[").replace("}}", "]]")
        static_projection = ";".join(
            part for part in converted.split(";") if part and "[[" not in part
        )
        dynamic_projection = ";".join(
            part for part in converted.split(";") if "[[" in part
        )
        if static_projection and static_projection not in benchmark_catalog.styles:
            raise RuntimeError("benchmarks.html: static style projection was not preserved")
        if dynamic_projection and f'data-bench-style="{dynamic_projection}"' not in benchmarks:
            raise RuntimeError("benchmarks.html: dynamic style projection was not preserved")


    from theme_palette import apply_theme_palette
    apply_theme_palette(WEBSITE)


GENERATED_PATHS = (
    "static/project-benchmark-template.json",
    "static/css/project-benchmarks.css",
    "static/css/benchmarks-design.css",
    "static/js/benchmarks-design.mjs",
)


def check_generated() -> None:
    """Regenerate outside the worktree and compare every translated byte."""
    global WEBSITE, DESIGN_SOURCE
    checked_in = WEBSITE
    with tempfile.TemporaryDirectory(prefix="bioseq-design-check-") as temporary:
        WEBSITE = Path(temporary) / "website"
        DESIGN_SOURCE = WEBSITE / "design_source"
        try:
            sync_sources()
            write_generated()
            compared = list(GENERATED_PATHS)
            compared.extend(f"design_source/{relative}" for relative in SOURCE_FILES)
            compared.extend(f"static/{target}" for _, target in STATIC_COPIES)
            drift = []
            for relative in compared:
                expected = WEBSITE / relative
                actual = checked_in / relative
                if not actual.is_file() or actual.read_bytes() != expected.read_bytes():
                    drift.append(relative)

            expected_design_files = {
                Path("design_source") / relative for relative in SOURCE_FILES
            }
            actual_design_files = {
                path.relative_to(checked_in)
                for path in (checked_in / "design_source").rglob("*")
                if (path.is_file() or path.is_symlink()) and path.name != ".DS_Store"
            }
            for relative in sorted(actual_design_files - expected_design_files):
                drift.append(f"unexpected {relative.as_posix()}")
            for relative in OBSOLETE_STATIC:
                actual = checked_in / "static" / relative
                if actual.exists() or actual.is_symlink():
                    drift.append(f"obsolete static/{relative}")
        finally:
            WEBSITE = checked_in
            DESIGN_SOURCE = WEBSITE / "design_source"
    if drift:
        raise RuntimeError("translated design drift: " + ", ".join(sorted(set(drift))))


def main() -> None:
    if sys.argv[1:] == ["--check"]:
        check_generated()
        return
    if sys.argv[1:]:
        raise SystemExit("usage: translate_reference_design.py [--check]")
    sync_sources()
    write_generated()


if __name__ == "__main__":
    main()
