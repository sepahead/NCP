#!/usr/bin/env python3
"""Generate NCP's documentation and publication diagrams as light and dark SVG.

The figures use the repository's adaptation of the pid-rs publication design
language: an ivory sheet, lapis and turquoise structure, saffron accent rules,
Source Sans Pro labels, and Latin Modern Roman body text. Every state and
relationship has a text label. Color only repeats that meaning.

The generator measures every label with committed advance widths from the exact
font files (``scripts/diagram_font_metrics.v1.json``). It then checks each
figure before it writes or accepts any byte:

* each label fits inside its container with the primary font and with the
  Arial-metric Liberation fonts that a browser can substitute;
* labels do not overlap each other, connectors, or unrelated boxes;
* connectors start and end on their named boxes and cross no other box;
* text contrast is at least 4.5:1 in both themes;
* each public SVG meets the direct-view accessibility contract.

Output: docs/diagrams/<name>-{light,dark}.svg for every entry in DIAGRAMS.

Run from the repository root:

    python3 scripts/gen_diagrams.py                        # write the SVGs
    python3 scripts/gen_diagrams.py --check                # compare and validate
    python3 scripts/gen_diagrams.py --write-font-metrics   # refresh the widths
    python3 scripts/gen_diagrams.py --check-font-metrics   # compare the widths

The font-metric modes read the installed TeX Live and Liberation font files.
The other modes use only the Python standard library and the committed widths.
The SVGs are presentation material. They carry no protocol semantics.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import lzma
import math
import re
import shutil
import struct
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "docs" / "diagrams"
METRICS_PATH = ROOT / "scripts" / "diagram_font_metrics.v1.json"

# ─────────────────────────────── font metrics ───────────────────────────────

# Each role names one exact font file. The browser stack in SVG_FONT_STACKS can
# substitute the "check" font on a host that lacks the primary font.
FONT_FILES = {
    "sans-400": ("kpsewhich", "SourceSansPro-Regular.otf"),
    "sans-600": ("kpsewhich", "SourceSansPro-Semibold.otf"),
    "sans-700": ("kpsewhich", "SourceSansPro-Bold.otf"),
    "sans-400-italic": ("kpsewhich", "SourceSansPro-RegularIt.otf"),
    "sans-600-italic": ("kpsewhich", "SourceSansPro-SemiboldIt.otf"),
    "serif-400": ("kpsewhich", "lmroman10-regular.otf"),
    "serif-400-italic": ("kpsewhich", "lmroman10-italic.otf"),
    "check-sans-400": ("fc-match", "Liberation Sans:style=Regular"),
    "check-sans-700": ("fc-match", "Liberation Sans:style=Bold"),
    "check-sans-400-italic": ("fc-match", "Liberation Sans:style=Italic"),
    "check-sans-700-italic": ("fc-match", "Liberation Sans:style=Bold Italic"),
    "check-serif-400": ("fc-match", "Liberation Serif:style=Regular"),
    "check-serif-400-italic": ("fc-match", "Liberation Serif:style=Italic"),
}
# Browsers render these fonts when the primary font is absent. Liberation Sans
# and Liberation Serif have Arial and Times New Roman metrics.
CHECK_FONT = {
    "sans-400": "check-sans-400",
    "sans-600": "check-sans-700",
    "sans-700": "check-sans-700",
    "sans-400-italic": "check-sans-400-italic",
    "sans-600-italic": "check-sans-700-italic",
    "serif-400": "check-serif-400",
    "serif-400-italic": "check-serif-400-italic",
}
SVG_FONT_STACKS = {
    "sans": "'Source Sans Pro', 'Source Sans 3', Arial, 'Liberation Sans', "
    "'Helvetica Neue', Helvetica, sans-serif",
    "serif": "'Latin Modern Roman', 'LM Roman 10', 'Times New Roman', "
    "'Liberation Serif', Times, serif",
}
METRIC_CHARACTERS = "".join(chr(code) for code in range(32, 127)) + (
    "·→←↑↓↔≤≥×−–—…≠∑ΔΣτλρ≈′°µ‖∞⇒‘’“”§"
)


def _sfnt_tables(data: bytes) -> dict[str, tuple[int, int]]:
    count = struct.unpack(">H", data[4:6])[0]
    tables = {}
    for index in range(count):
        tag, _checksum, offset, length = struct.unpack(
            ">4sIII", data[12 + 16 * index : 28 + 16 * index]
        )
        tables[tag.decode("latin-1")] = (offset, length)
    return tables


def _sfnt_cmap(data: bytes, tables: dict[str, tuple[int, int]]) -> dict[int, int]:
    offset, _ = tables["cmap"]
    count = struct.unpack(">H", data[offset + 2 : offset + 4])[0]
    ranked = {(3, 10): 0, (0, 4): 1, (3, 1): 2, (0, 3): 3}
    best = None
    for index in range(count):
        platform, encoding, sub = struct.unpack(
            ">HHI", data[offset + 4 + 8 * index : offset + 12 + 8 * index]
        )
        fmt = struct.unpack(">H", data[offset + sub : offset + sub + 2])[0]
        rank = ranked.get((platform, encoding))
        if rank is not None and fmt in (4, 12) and (best is None or rank < best[0]):
            best = (rank, offset + sub, fmt)
    if best is None:
        raise ValueError("font has no Unicode cmap subtable")
    _, base, fmt = best
    mapping: dict[int, int] = {}
    if fmt == 12:
        groups = struct.unpack(">I", data[base + 12 : base + 16])[0]
        for group in range(groups):
            start, end, glyph = struct.unpack(
                ">III", data[base + 16 + 12 * group : base + 28 + 12 * group]
            )
            for code in range(start, end + 1):
                mapping[code] = glyph + code - start
        return mapping
    segments = struct.unpack(">H", data[base + 6 : base + 8])[0] // 2
    width = 2 * segments
    ends = struct.unpack(f">{segments}H", data[base + 14 : base + 14 + width])
    starts = struct.unpack(
        f">{segments}H", data[base + 16 + width : base + 16 + 2 * width]
    )
    deltas = struct.unpack(
        f">{segments}h", data[base + 16 + 2 * width : base + 16 + 3 * width]
    )
    range_base = base + 16 + 3 * width
    ranges = struct.unpack(f">{segments}H", data[range_base : range_base + width])
    for index in range(segments):
        for code in range(starts[index], ends[index] + 1):
            if code == 0xFFFF:
                continue
            if ranges[index] == 0:
                glyph = (code + deltas[index]) & 0xFFFF
            else:
                address = (
                    range_base + 2 * index + ranges[index] + 2 * (code - starts[index])
                )
                glyph = struct.unpack(">H", data[address : address + 2])[0]
                if glyph:
                    glyph = (glyph + deltas[index]) & 0xFFFF
            if glyph:
                mapping[code] = glyph
    return mapping


def _font_record(path: Path) -> dict:
    data = path.read_bytes()
    tables = _sfnt_tables(data)
    head = tables["head"][0]
    units = struct.unpack(">H", data[head + 18 : head + 20])[0]
    hhea = tables["hhea"][0]
    metric_count = struct.unpack(">H", data[hhea + 34 : hhea + 36])[0]
    hmtx = tables["hmtx"][0]
    advances = [
        struct.unpack(">H", data[hmtx + 4 * index : hmtx + 4 * index + 2])[0]
        for index in range(metric_count)
    ]
    os2 = tables["OS/2"][0]
    ascender, descender = struct.unpack(">hh", data[os2 + 68 : os2 + 72])
    cmap = _sfnt_cmap(data, tables)
    widths = {}
    for character in METRIC_CHARACTERS:
        glyph = cmap.get(ord(character))
        if glyph is None:
            continue
        advance = advances[glyph] if glyph < metric_count else advances[-1]
        widths[character] = round(advance * 1000 / units)
    return {
        "file": path.name,
        "sha256": hashlib.sha256(data).hexdigest(),
        "ascender": round(ascender * 1000 / units),
        "descender": round(descender * 1000 / units),
        "widths": widths,
    }


def _locate_font(method: str, name: str) -> Path:
    tool = shutil.which("kpsewhich" if method == "kpsewhich" else "fc-match")
    if tool is None:
        raise SystemExit(f"font lookup tool is absent for {name}")
    command = [tool, name] if method == "kpsewhich" else [tool, "-f", "%{file}", name]
    found = subprocess.run(command, capture_output=True, text=True, check=False)
    path = Path(found.stdout.strip())
    if found.returncode != 0 or not path.is_file():
        raise SystemExit(f"font file is absent: {name}")
    return path


def measured_font_metrics() -> dict:
    fonts = {}
    for role, (method, name) in FONT_FILES.items():
        path = _locate_font(method, name)
        record = _font_record(path)
        if role.startswith("check-") is False and len(record["widths"]) != len(
            METRIC_CHARACTERS
        ):
            missing = "".join(c for c in METRIC_CHARACTERS if c not in record["widths"])
            if role.startswith("sans"):
                raise SystemExit(f"{name} lacks required glyphs: {missing!r}")
        fonts[role] = record
    return {
        "schema": "ncp.diagram-font-metrics.v1",
        "units": "advance width in thousandths of one em",
        "characters": METRIC_CHARACTERS,
        "fonts": fonts,
    }


def _metrics_bytes(metrics: dict) -> bytes:
    return (
        json.dumps(metrics, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    ).encode("utf-8")


FONT_METRICS = (
    json.loads(METRICS_PATH.read_text(encoding="utf-8"))
    if METRICS_PATH.is_file()
    else None
)


def text_width(text: str, role: str, size: float, letter_spacing: float = 0.0) -> float:
    """Return the advance width of text in SVG user units."""
    if FONT_METRICS is None:
        raise SystemExit("run: python3 scripts/gen_diagrams.py --write-font-metrics")
    widths = FONT_METRICS["fonts"][role]["widths"]
    total = 0.0
    for character in text:
        advance = widths.get(character)
        if advance is None:
            if role.startswith("check-"):
                # A host font substitutes one missing symbol. Charge one em.
                advance = 1000
            else:
                raise ValueError(f"font {role} has no measured glyph {character!r}")
        total += advance
    return total * size / 1000 + letter_spacing * len(text)


def font_extent(role: str, size: float) -> tuple[float, float]:
    record = FONT_METRICS["fonts"][role]
    return record["ascender"] * size / 1000, -record["descender"] * size / 1000


# ───────────────────────────────── themes ───────────────────────────────────

NCP2_LIGHT = {
    "name": "light",
    "sheet": "#F7F3E9",
    "card": "#FCFBF7",
    "tint": "#E4EDEE",
    "note": "#EFE9DB",
    "ink": "#2C3E50",
    "muted": "#4D5C64",
    "lapis": "#1F3F60",
    "turquoise": "#1F6968",
    "mineral": "#D2E0E2",
    "rule": "#C8D5D8",
    "saffron": "#B28218",
    "bronze": "#7A5500",
    "pomegranate": "#743E37",
    "on_accent": "#FAF8F2",
    "hatch": "#B28218",
}
NCP2_DARK = {
    "name": "dark",
    "sheet": "#0D1826",
    "card": "#142336",
    "tint": "#172B42",
    "note": "#1B2E43",
    "ink": "#FAF8F2",
    "muted": "#9DB0C0",
    "lapis": "#6FA8DC",
    "turquoise": "#4EC6C2",
    "mineral": "#2C435D",
    "rule": "#2C435D",
    "saffron": "#E5BA48",
    "bronze": "#E5BA48",
    "pomegranate": "#E0867B",
    "on_accent": "#0D1826",
    "hatch": "#E5BA48",
}
NCP2_THEMES = (NCP2_LIGHT, NCP2_DARK)


THEMES = NCP2_THEMES


def themes_for(_name: str) -> tuple[dict, dict]:
    return NCP2_THEMES


TEXT_TOKENS = ("ink", "muted", "lapis", "turquoise", "bronze", "pomegranate")


def _luminance(color: str) -> float:
    channels = [int(color[index : index + 2], 16) / 255 for index in (1, 3, 5)]
    linear = [
        value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
        for value in channels
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast_ratio(first: str, second: str) -> float:
    high, low = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


# ─────────────────────────────── text styles ────────────────────────────────


@dataclass(frozen=True)
class Style:
    family: str
    size: float
    weight: int = 400
    italic: bool = False
    color: str = "ink"
    spacing: float = 0.0

    @property
    def role(self) -> str:
        role = f"{self.family}-{self.weight}"
        return role + "-italic" if self.italic else role


EYEBROW = Style("sans", 24, 700, color="muted", spacing=2.0)
HEADING = Style("sans", 38, 700, color="lapis")
TITLE = Style("sans", 28, 700)
TITLE_NARROW = Style("sans", 26, 700)
SUBTITLE = Style("sans", 25, 600, color="turquoise")
LABEL = Style("sans", 25, 600, color="muted")
SMALL = Style("sans", 24, 600, color="muted")
BODY = Style("serif", 25)
BODY_ITALIC = Style("serif", 25, italic=True)
BADGE = Style("sans", 24, 700, color="on_accent", spacing=1.0)
MIN_TEXT_SIZE = 24


def esc(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def fmt(value: float) -> str:
    text = f"{value:.1f}"
    return text[:-2] if text.endswith(".0") else text


# ──────────────────────────────── geometry ──────────────────────────────────


@dataclass(frozen=True)
class Box:
    x: float
    y: float
    w: float
    h: float

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h

    @property
    def cx(self) -> float:
        return self.x + self.w / 2

    @property
    def cy(self) -> float:
        return self.y + self.h / 2

    def inset(self, amount: float) -> Box:
        return Box(
            self.x + amount, self.y + amount, self.w - 2 * amount, self.h - 2 * amount
        )

    def contains(
        self, other: Box, margin: float = 0.0, vertical: float | None = None
    ) -> bool:
        vertical = margin if vertical is None else vertical
        return (
            other.x >= self.x + margin - 1e-6
            and other.y >= self.y + vertical - 1e-6
            and other.right <= self.right - margin + 1e-6
            and other.bottom <= self.bottom - vertical + 1e-6
        )

    def intersects(self, other: Box, gap: float = 0.0) -> bool:
        return not (
            other.x >= self.right + gap
            or other.right <= self.x - gap
            or other.y >= self.bottom + gap
            or other.bottom <= self.y - gap
        )

    def on_border(self, x: float, y: float, tolerance: float = 0.6) -> bool:
        inside_x = self.x - tolerance <= x <= self.right + tolerance
        inside_y = self.y - tolerance <= y <= self.bottom + tolerance
        near_x = abs(x - self.x) <= tolerance or abs(x - self.right) <= tolerance
        near_y = abs(y - self.y) <= tolerance or abs(y - self.bottom) <= tolerance
        return (near_x and inside_y) or (near_y and inside_x)


def segment_hits_box(a: tuple[float, float], b: tuple[float, float], box: Box) -> bool:
    """Return true when an open segment passes through a box interior."""
    (x0, y0), (x1, y1) = a, b
    left, top, right, bottom = box.x, box.y, box.right, box.bottom
    t0, t1 = 0.0, 1.0
    dx, dy = x1 - x0, y1 - y0
    for p, q in (
        (-dx, x0 - left),
        (dx, right - x0),
        (-dy, y0 - top),
        (dy, bottom - y0),
    ):
        if abs(p) < 1e-9:
            if q <= 0:
                return False
            continue
        r = q / p
        if p < 0:
            t0 = max(t0, r)
        else:
            t1 = min(t1, r)
        if t0 >= t1:
            return False
    # Ignore contact that only touches the boundary at an endpoint.
    return t1 - t0 > 1e-6 and not (t1 - t0) * math.hypot(dx, dy) < 0.5


# ──────────────────────────────── canvas ────────────────────────────────────


@dataclass
class Text:
    x: float
    y: float
    runs: list[tuple[str, Style]]
    anchor: str
    container: str | None
    primary: Box = field(init=False)
    check: Box = field(init=False)

    def __post_init__(self) -> None:
        self.primary = self._box("primary")
        self.check = self._box("check")

    @property
    def content(self) -> str:
        return "".join(text for text, _ in self.runs)

    def width(self, which: str) -> float:
        total = 0.0
        for text, style in self.runs:
            role = style.role if which == "primary" else CHECK_FONT[style.role]
            total += text_width(text, role, style.size, style.spacing)
        return total

    def _box(self, which: str) -> Box:
        width = self.width(which)
        ascent = max(font_extent(style.role, style.size)[0] for _, style in self.runs)
        descent = max(font_extent(style.role, style.size)[1] for _, style in self.runs)
        # Typographic extents include accent room. Use the cap and descender box.
        top = self.y - 0.72 * max(style.size for _, style in self.runs)
        bottom = self.y + 0.22 * max(style.size for _, style in self.runs)
        del ascent, descent
        if self.anchor == "start":
            left = self.x
        elif self.anchor == "middle":
            left = self.x - width / 2
        else:
            left = self.x - width
        return Box(left, top, width, bottom - top)


@dataclass
class Node:
    name: str
    box: Box
    parent: str | None
    solid: bool = True


@dataclass
class Connector:
    name: str
    points: list[tuple[float, float]]
    start: str
    end: str
    color: str
    dashed: bool
    arrow_end: bool
    arrow_start: bool
    width: float
    through: tuple[str, ...] = ()


class Canvas:
    """Collect one figure, then render or validate it for either theme."""

    def __init__(self, name: str, width: float, height: float, title: str, desc: str):
        self.name = name
        self.width = width
        self.height = height
        self.title = title
        self.desc = desc
        self.nodes: dict[str, Node] = {}
        self.texts: list[Text] = []
        self.connectors: list[Connector] = []
        self.shapes: list[tuple] = []
        self.overlays: list[tuple] = []
        self.node("canvas", Box(0, 0, width, height), parent=None, solid=False)

    # Registration ---------------------------------------------------------

    def node(
        self, name: str, box: Box, parent: str | None = "canvas", solid: bool = True
    ) -> Box:
        if name in self.nodes:
            raise ValueError(f"{self.name}: duplicate node {name}")
        self.nodes[name] = Node(name, box, parent, solid)
        return box

    def shape(self, kind: str, overlay: bool = False, **values) -> None:
        (self.overlays if overlay else self.shapes).append((kind, values))

    def text(
        self,
        x: float,
        y: float,
        value: str | list[tuple[str, Style]],
        style: Style = BODY,
        anchor: str = "start",
        container: str | None = "canvas",
    ) -> Text:
        runs = [(value, style)] if isinstance(value, str) else value
        item = Text(x, y, runs, anchor, container)
        self.texts.append(item)
        return item

    def connector(
        self,
        name: str,
        points: list[tuple[float, float]],
        start: str,
        end: str,
        color: str = "turquoise",
        dashed: bool = False,
        arrow_end: bool = True,
        arrow_start: bool = False,
        width: float = 4.0,
        through: tuple[str, ...] = (),
    ) -> None:
        self.connectors.append(
            Connector(
                name,
                points,
                start,
                end,
                color,
                dashed,
                arrow_end,
                arrow_start,
                width,
                through,
            )
        )

    # Rendering ------------------------------------------------------------

    def render(self, theme: dict) -> str:
        colors = sorted(
            {c.color for c in self.connectors if c.arrow_end or c.arrow_start}
        )
        slug = re.sub(r"[^a-z0-9]+", "-", self.name)
        out = [
            f'<svg xmlns="http://www.w3.org/2000/svg" xml:lang="en" width="{fmt(self.width)}" '
            f'height="{fmt(self.height)}" viewBox="0 0 {fmt(self.width)} {fmt(self.height)}" '
            f'role="img" aria-labelledby="{slug}-title {slug}-desc">',
            f'<title id="{slug}-title">{esc(self.title)}</title>',
            f'<desc id="{slug}-desc">{esc(self.desc)}</desc>',
            "<defs>",
            "<style>"
            f".s{{font-family:{SVG_FONT_STACKS['sans']}}}"
            f".r{{font-family:{SVG_FONT_STACKS['serif']}}}"
            "</style>",
        ]
        for color in colors:
            fill = theme[color]
            out.append(
                f'<marker id="{slug}-arrow-{color}" viewBox="0 0 16 14" refX="16" refY="7" '
                'markerWidth="16" markerHeight="14" markerUnits="userSpaceOnUse" '
                f'orient="auto-start-reverse"><path d="M0,0 L16,7 L0,14 z" fill="{fill}"/>'
                "</marker>"
            )
        out.append(
            f'<pattern id="{slug}-hatch" width="12" height="12" patternUnits="userSpaceOnUse" '
            f'patternTransform="rotate(40)"><line x1="0" y1="0" x2="0" y2="12" '
            f'stroke="{theme["hatch"]}" stroke-width="3"/></pattern>'
        )
        out.append("</defs>")
        out.append(
            f'<rect width="{fmt(self.width)}" height="{fmt(self.height)}" fill="{theme["sheet"]}"/>'
        )
        for kind, values in self.shapes:
            out.append(self._shape(kind, values, theme, slug))
        for connector in self.connectors:
            out.append(self._connector(connector, theme, slug))
        for kind, values in self.overlays:
            out.append(self._shape(kind, values, theme, slug))
        for item in self.texts:
            out.append(self._text(item, theme))
        out.append("</svg>")
        return "\n".join(out) + "\n"

    def _shape(self, kind: str, v: dict, theme: dict, slug: str) -> str:
        def color(token: str | None) -> str:
            if token is None:
                return "none"
            if token == "hatch":
                return f"url(#{slug}-hatch)"
            return theme[token]

        if kind == "rect":
            dash = f' stroke-dasharray="{v["dash"]}"' if v.get("dash") else ""
            stroke = (
                f' stroke="{color(v.get("stroke"))}" stroke-width="{fmt(v.get("stroke_width", 3))}"'
                if v.get("stroke")
                else ""
            )
            return (
                f'<rect x="{fmt(v["x"])}" y="{fmt(v["y"])}" width="{fmt(v["w"])}" '
                f'height="{fmt(v["h"])}" rx="{fmt(v.get("rx", 0))}" fill="{color(v.get("fill"))}"'
                f"{stroke}{dash}/>"
            )
        if kind == "line":
            dash = f' stroke-dasharray="{v["dash"]}"' if v.get("dash") else ""
            return (
                f'<path d="M{fmt(v["x1"])} {fmt(v["y1"])} L{fmt(v["x2"])} {fmt(v["y2"])}" '
                f'stroke="{color(v["stroke"])}" stroke-width="{fmt(v.get("width", 2))}" '
                f'fill="none" stroke-linecap="butt"{dash}/>'
            )
        if kind == "circle":
            stroke = (
                f' stroke="{color(v["stroke"])}" stroke-width="{fmt(v.get("stroke_width", 3))}"'
                if v.get("stroke")
                else ""
            )
            return (
                f'<circle cx="{fmt(v["cx"])}" cy="{fmt(v["cy"])}" r="{fmt(v["r"])}" '
                f'fill="{color(v.get("fill"))}"{stroke}/>'
            )
        if kind == "cap":
            # A header bar with rounded top corners that matches its card.
            x, y, w, h, r = v["x"], v["y"], v["w"], v["h"], v["rx"]
            return (
                f'<path d="M{fmt(x)} {fmt(y + h)} L{fmt(x)} {fmt(y + r)} '
                f"Q{fmt(x)} {fmt(y)} {fmt(x + r)} {fmt(y)} L{fmt(x + w - r)} {fmt(y)} "
                f'Q{fmt(x + w)} {fmt(y)} {fmt(x + w)} {fmt(y + r)} L{fmt(x + w)} {fmt(y + h)} Z" '
                f'fill="{color(v["fill"])}"/>'
            )
        raise ValueError(f"unknown shape {kind}")

    def _connector(self, c: Connector, theme: dict, slug: str) -> str:
        d = "M" + " L".join(f"{fmt(x)} {fmt(y)}" for x, y in c.points)
        dash = ' stroke-dasharray="12 9"' if c.dashed else ""
        marker = ""
        if c.arrow_end:
            marker += f' marker-end="url(#{slug}-arrow-{c.color})"'
        if c.arrow_start:
            marker += f' marker-start="url(#{slug}-arrow-{c.color})"'
        # Shorten the stroke under an arrowhead so the square cap cannot show.
        return (
            f'<path d="{d}" fill="none" stroke="{theme[c.color]}" '
            f'stroke-width="{fmt(c.width)}" stroke-linejoin="round"{dash}{marker}/>'
        )

    def _text(self, item: Text, theme: dict) -> str:
        parts = []
        for index, (value, style) in enumerate(item.runs):
            attributes = self._style_attributes(style, theme)
            if index == 0:
                first = attributes
            else:
                parts.append(f"<tspan {attributes}>{esc(value)}</tspan>")
                continue
            parts.append(esc(value))
        anchor = "" if item.anchor == "start" else f' text-anchor="{item.anchor}"'
        return (
            f'<text x="{fmt(item.x)}" y="{fmt(item.y)}" {first}{anchor}>'
            + "".join(parts)
            + "</text>"
        )

    @staticmethod
    def _style_attributes(style: Style, theme: dict) -> str:
        family = "s" if style.family == "sans" else "r"
        attributes = [
            f'class="{family}"',
            f'font-size="{fmt(style.size)}"',
            f'fill="{theme[style.color]}"',
        ]
        if style.weight != 400:
            attributes.append(f'font-weight="{style.weight}"')
        if style.italic:
            attributes.append('font-style="italic"')
        if style.spacing:
            attributes.append(f'letter-spacing="{fmt(style.spacing)}"')
        return " ".join(attributes)

    # Validation -----------------------------------------------------------

    def ancestors(self, name: str) -> set[str]:
        result = set()
        current = self.nodes[name].parent
        while current is not None:
            result.add(current)
            current = self.nodes[current].parent
        return result

    def problems(self) -> list[str]:
        problems: list[str] = []
        label = self.name
        canvas = self.nodes["canvas"].box
        for item in self.texts:
            for _, style in item.runs:
                if style.size < MIN_TEXT_SIZE:
                    problems.append(
                        f"{label}: text {item.content!r} is below {MIN_TEXT_SIZE}"
                    )
            container = self.nodes.get(item.container or "canvas")
            if container is None:
                problems.append(
                    f"{label}: text {item.content!r} names an unknown container"
                )
                continue
            margin = 12 if container.name != "canvas" else 20
            if not container.box.contains(item.primary, margin, 6):
                problems.append(
                    f"{label}: text {item.content!r} does not fit {container.name} "
                    f"with {margin} units of padding"
                )
            if not container.box.contains(item.check, 4, 2):
                problems.append(
                    f"{label}: text {item.content!r} does not fit {container.name} "
                    "with the Arial-metric browser font"
                )
            if not canvas.contains(item.check, 8):
                problems.append(f"{label}: text {item.content!r} leaves the canvas")
        for index, first in enumerate(self.texts):
            for second in self.texts[index + 1 :]:
                if first.primary.intersects(second.primary, 2):
                    problems.append(
                        f"{label}: texts {first.content!r} and {second.content!r} overlap"
                    )
                elif first.check.intersects(second.check, 0):
                    problems.append(
                        f"{label}: texts {first.content!r} and {second.content!r} overlap "
                        "with the Arial-metric browser font"
                    )
        solid = [
            node for node in self.nodes.values() if node.solid and node.name != "canvas"
        ]
        for index, first in enumerate(solid):
            for second in solid[index + 1 :]:
                if first.parent != second.parent:
                    continue
                if first.box.intersects(second.box, 0):
                    problems.append(
                        f"{label}: boxes {first.name} and {second.name} overlap"
                    )
        for item in self.texts:
            owner = item.container or "canvas"
            for node in solid:
                if node.name == owner or node.name in self.ancestors(owner):
                    continue
                if owner in self.ancestors(node.name):
                    # A text can sit in its container beside a nested box.
                    if node.box.intersects(item.primary, 2):
                        problems.append(
                            f"{label}: text {item.content!r} overlaps nested box {node.name}"
                        )
                    continue
                if node.box.intersects(item.primary, 2):
                    problems.append(
                        f"{label}: text {item.content!r} overlaps box {node.name}"
                    )
        for connector in self.connectors:
            name = f"{label}: connector {connector.name}"
            start = self.nodes.get(connector.start)
            end = self.nodes.get(connector.end)
            if start is None or end is None:
                problems.append(f"{name} names an unknown endpoint")
                continue
            if not start.box.on_border(*connector.points[0]):
                problems.append(f"{name} does not start on {connector.start}")
            if not end.box.on_border(*connector.points[-1]):
                problems.append(f"{name} does not end on {connector.end}")
            allowed = {connector.start, connector.end, "canvas", *connector.through}
            allowed |= self.ancestors(connector.start) | self.ancestors(connector.end)
            segments = list(zip(connector.points, connector.points[1:]))
            for a, b in segments:
                if a[0] != b[0] and a[1] != b[1]:
                    problems.append(f"{name} has a diagonal segment")
                for node in solid:
                    if node.name in allowed:
                        continue
                    if segment_hits_box(a, b, node.box):
                        problems.append(f"{name} crosses box {node.name}")
                for item in self.texts:
                    if item.container in connector.through:
                        continue
                    if segment_hits_box(a, b, item.primary.inset(-3)):
                        problems.append(f"{name} crosses text {item.content!r}")
            for a, b in segments[1:-1]:
                if math.hypot(b[0] - a[0], b[1] - a[1]) < 12:
                    problems.append(f"{name} has a segment shorter than 12 units")
            if connector.arrow_end:
                a, b = segments[-1]
                if math.hypot(b[0] - a[0], b[1] - a[1]) < 30:
                    problems.append(f"{name} has no room for its arrowhead")
            if connector.arrow_start:
                a, b = segments[0]
                if math.hypot(b[0] - a[0], b[1] - a[1]) < 30:
                    problems.append(f"{name} has no room for its start arrowhead")
        return problems


# ─────────────────────────────── components ────────────────────────────────

WIDTH = 1600
MARGIN = 52
LINE = 33  # body line pitch
TITLE_LINE = 32


def measure(text: str, style: Style) -> float:
    """Return the wider of the primary and browser-substitute widths."""
    return max(
        text_width(text, style.role, style.size, style.spacing),
        text_width(text, CHECK_FONT[style.role], style.size, style.spacing),
    )


NBSP = "\u00a0"


def wrap(text: str, style: Style, width: float) -> list[str]:
    """Wrap on ordinary spaces only. A no-break space keeps a formula together."""
    text = text.replace("NOT RUN", f"NOT{NBSP}RUN")
    lines: list[str] = []
    current = ""
    for word in [part.replace(NBSP, " ") for part in text.split(" ") if part]:
        trial = word if not current else f"{current} {word}"
        if measure(trial, style) <= width:
            current = trial
            continue
        if not current:
            raise ValueError(f"word {word!r} is wider than {width}")
        lines.append(current)
        current = word
        if measure(current, style) > width:
            raise ValueError(f"word {word!r} is wider than {width}")
    if current:
        lines.append(current)
    return lines


def header(
    c: Canvas,
    eyebrow: str,
    heading: str,
    status: str | None = None,
    color: str = "lapis",
) -> float:
    if status:
        pill(c, "status", c.width - MARGIN, 18, status, color, anchor="end")
    c.text(MARGIN, 46, eyebrow, EYEBROW)
    c.shape(
        "line", x1=MARGIN, y1=66, x2=c.width - MARGIN, y2=66, stroke="rule", width=2
    )
    c.shape("line", x1=MARGIN, y1=66, x2=MARGIN + 208, y2=66, stroke="saffron", width=7)
    c.text(MARGIN, 114, heading, HEADING)
    return 146


@dataclass
class CardLayout:
    box: Box
    body_x: float
    body_y: float
    body_width: float


def card(
    c: Canvas,
    name: str,
    x: float,
    y: float,
    w: float,
    title: str | list[str],
    body: str | list[str] = (),
    *,
    h: float | None = None,
    accent: str = "lapis",
    number: str | None = None,
    subtitle: str | None = None,
    parent: str = "canvas",
    tint: bool = False,
    dashed: bool = False,
    title_style: Style = TITLE,
    body_style: Style = BODY,
    extra: float = 0.0,
    rule_offset: float | None = None,
    measure_only: bool = False,
) -> CardLayout | tuple[float, float]:
    """Draw a pid-rs card: accent cap, optional step number, title, rule, and body."""
    pad = 26
    title_x = x + (70 if number else pad)
    title_width = x + w - (22 if number else pad) - title_x
    titles: list[str] = []
    for part in title if isinstance(title, list) else [title]:
        titles.extend(wrap(part, title_style, title_width))
    subtitles = wrap(subtitle, SUBTITLE, w - 2 * pad) if subtitle else []
    body_width = w - 2 * pad
    lines: list[str] = []
    for paragraph in [body] if isinstance(body, str) else body:
        lines.extend(wrap(paragraph, body_style, body_width))
    title_base = y + 60
    subtitle_base = title_base + (len(titles) - 1) * TITLE_LINE + 32
    last_head = (
        subtitle_base + (len(subtitles) - 1) * 30
        if subtitles
        else title_base + (len(titles) - 1) * TITLE_LINE
    )
    rule_y = last_head + 20
    if rule_offset is not None:
        if y + rule_offset + 1e-6 < rule_y:
            raise ValueError(f"{c.name}: card {name} needs a larger rule offset")
        rule_y = y + rule_offset
    body_y = rule_y + 38
    if lines:
        needed = (body_y - y) + (len(lines) - 1) * LINE + 22 + extra
    else:
        needed = rule_y - y + 10 + extra
    if measure_only:
        return needed, rule_y - y
    if h is None:
        h = needed
    elif h + 1e-6 < needed:
        raise ValueError(f"{c.name}: card {name} needs {needed} units of height")
    box = c.node(name, Box(x, y, w, h), parent)
    c.shape(
        "rect",
        x=x,
        y=y,
        w=w,
        h=h,
        rx=14,
        fill="tint" if tint else "card",
        stroke=accent,
        stroke_width=3,
        dash="12 8" if dashed else None,
    )
    if not dashed:
        c.shape("cap", x=x, y=y, w=w, h=14, rx=14, fill=accent)
    if number:
        badge(c, f"{name}-number", x + 38, y + 51, number, accent, parent=name)
    for index, line in enumerate(titles):
        c.text(
            title_x, title_base + index * TITLE_LINE, line, title_style, container=name
        )
    for index, line in enumerate(subtitles):
        c.text(x + pad, subtitle_base + index * 30, line, SUBTITLE, container=name)
    if lines:
        c.shape(
            "line",
            x1=x + pad,
            y1=rule_y,
            x2=x + w - pad,
            y2=rule_y,
            stroke="rule",
            width=2,
        )
        for index, line in enumerate(lines):
            c.text(x + pad, body_y + index * LINE, line, body_style, container=name)
    return CardLayout(box, x + pad, body_y + len(lines) * LINE, body_width)


def badge(
    c: Canvas,
    name: str,
    cx: float,
    cy: float,
    label: str,
    color: str,
    parent: str = "canvas",
    overlay: bool = False,
) -> Box:
    """Draw a filled circle with a short label, such as a step number."""
    radius = max(21.0, measure(label, BADGE) / 2 + 14)
    box = c.node(name, Box(cx - radius, cy - radius, 2 * radius, 2 * radius), parent)
    c.shape("circle", overlay=overlay, cx=cx, cy=cy, r=radius, fill=color)
    c.text(cx, cy + 8.5, label, BADGE, anchor="middle", container=name)
    return box


def card_row(
    c: Canvas,
    y: float,
    specs: list[dict],
    *,
    x: float = MARGIN,
    width: float | None = None,
    gap: float = 32,
) -> list[CardLayout]:
    """Draw equal-width, equal-height cards. Each spec holds card() arguments."""
    width = (c.width - 2 * MARGIN) if width is None else width
    count = len(specs)
    each = (width - (count - 1) * gap) / count

    def arguments(spec: dict) -> dict:
        return {k: v for k, v in spec.items() if k != "name"}

    offset = max(
        card(c, spec["name"], 0, y, each, **arguments(spec), measure_only=True)[1]
        for spec in specs
    )
    height = max(
        card(
            c,
            spec["name"],
            0,
            y,
            each,
            **arguments(spec),
            rule_offset=offset,
            measure_only=True,
        )[0]
        for spec in specs
    )
    layouts = []
    for index, spec in enumerate(specs):
        layouts.append(
            card(
                c,
                spec["name"],
                x + index * (each + gap),
                y,
                each,
                h=height,
                rule_offset=offset,
                **arguments(spec),
            )
        )
    return layouts


def pill(
    c: Canvas,
    name: str,
    x: float,
    y: float,
    label: str,
    color: str,
    *,
    anchor: str = "start",
    parent: str = "canvas",
) -> Box:
    width = measure(label, BADGE) + 34
    left = {"start": x, "middle": x - width / 2, "end": x - width}[anchor]
    box = c.node(name, Box(left, y, width, 38), parent)
    c.shape("rect", x=left, y=y, w=width, h=38, rx=19, fill=color)
    c.text(left + width / 2, y + 25.5, label, BADGE, anchor="middle", container=name)
    return box


def note(
    c: Canvas,
    name: str,
    y: float,
    label: str,
    body: str | list[str],
    *,
    x: float = MARGIN,
    w: float | None = None,
    style: Style = BODY,
) -> Box:
    w = c.width - 2 * MARGIN if w is None else w
    paragraphs = [body] if isinstance(body, str) else list(body)
    lines = []
    for paragraph in paragraphs:
        lines.extend(wrap(paragraph, style, w - 64))
    h = 58 + len(lines) * LINE + 6
    box = c.node(name, Box(x, y, w, h))
    c.shape(
        "rect", x=x, y=y, w=w, h=h, rx=10, fill="note", stroke="rule", stroke_width=2
    )
    c.shape(
        "line", x1=x + 28, y1=y, x2=x + 176, y2=y, stroke="saffron", width=5
    )
    c.text(x + 32, y + 38, label, SMALL, container=name)
    for index, line in enumerate(lines):
        c.text(x + 32, y + 76 + index * LINE, line, style, container=name)
    return box


def lines_at(
    c: Canvas,
    x: float,
    y: float,
    text: str | list[str],
    style: Style,
    width: float,
    container: str = "canvas",
    anchor: str = "start",
) -> float:
    paragraphs = [text] if isinstance(text, str) else list(text)
    offset = 0
    for paragraph in paragraphs:
        for line in wrap(paragraph, style, width):
            c.text(
                x, y + offset * LINE, line, style, anchor=anchor, container=container
            )
            offset += 1
    return y + offset * LINE


def legend_line(
    c: Canvas,
    name: str,
    x: float,
    y: float,
    label: str,
    color: str,
    *,
    dashed: bool = False,
) -> float:
    """Draw one legend sample and its label. Return the next free x."""
    c.node(name, Box(x, y - 22, 64, 30), solid=False)
    c.shape(
        "line",
        x1=x,
        y1=y - 8,
        x2=x + 56,
        y2=y - 8,
        stroke=color,
        width=4,
        dash="12 9" if dashed else None,
    )
    label_style = Style("sans", 25, 600, color="ink")
    c.text(x + 70, y, label, label_style)
    return x + 70 + measure(label, label_style) + 44


# ──────────────────────────────── diagrams ─────────────────────────────────

NOT_CERTIFICATION = "It is not release or certification evidence."
def lifeline(c: Canvas, name: str, cx: float, top: float, bottom: float) -> Box:
    """Register a lifeline as a thin box so messages attach to its sides."""
    box = c.node(name, Box(cx - 6, top, 12, bottom - top))
    c.shape(
        "line", x1=cx, y1=top, x2=cx, y2=bottom, stroke="muted", width=3, dash="4 8"
    )
    return box


def message(
    c: Canvas,
    name: str,
    source: Box,
    target: Box,
    y: float,
    label: str,
    source_name: str,
    target_name: str,
    color: str = "turquoise",
    dashed: bool = False,
) -> None:
    if source.cx < target.cx:
        points = [(source.right, y), (target.x, y)]
    else:
        points = [(source.x, y), (target.right, y)]
    c.connector(name, points, source_name, target_name, color, dashed=dashed)
    middle = (points[0][0] + points[1][0]) / 2
    c.text(middle, y - 16, label, Style("sans", 25, 600, color="ink"), anchor="middle")


def ncp2_call() -> Canvas:
    """NCP 2 for readers without a background in protocols: one session, three calls."""
    c = Canvas(
        "ncp2-call",
        WIDTH,
        1500,
        "An NCP 2 session: one round trip for each step",
        "A client opens a session, sends two steps and a close, and gets one response for each. "
        "Each request after open acknowledges the last response, so the session "
        f"forms one hash chain. NCP 2 is UNRELEASED. {NOT_CERTIFICATION}",
    )
    y = header(c, "NCP 2 EXCHANGE", "One request and one response for each step")
    notes_x = 900
    notes_w = WIDTH - MARGIN - notes_x
    client_head = card(c, "client", MARGIN, y + 6, 300, "Client", subtitle="Runs the experiment").box
    owner_head = card(
        c, "owner", 560, y + 6, 300, "Owner", subtitle="Runs one program", accent="turquoise"
    ).box
    explanations = [
        (
            "1",
            "Open the session",
            "The client names the application and its contract by identity. The owner answers "
            "with the largest frame size of the session and a fresh nonce, so no two openings "
            "share a chain.",
        ),
        (
            "2",
            "Acknowledge the last reply",
            "Each later request carries the digest of the last reply that the client accepted. "
            "This acknowledges that reply in the same round trip as the next step.",
        ),
        (
            "3",
            "A response is lost",
            "On Zenoh the client can send the same bytes again. If the owner still holds the "
            "reply, it returns that reply. A broken pipe ends the session.",
        ),
        (
            "4",
            "One hash chain",
            "The reply to each admitted request names that request. Each request after open names "
            "the previous reply. Rejections and retries need a separate record.",
        ),
    ]
    boxes = []
    cursor = owner_head.bottom + 30
    for number, title, body in explanations:
        layout = card(
            c,
            f"step-{number}",
            notes_x,
            cursor,
            notes_w,
            title,
            body,
            number=number,
            accent="lapis" if number == "2" else "turquoise",
        )
        boxes.append(layout.box)
        cursor = layout.box.bottom + 14
    bottom = cursor + 10
    client_line = lifeline(c, "client-line", client_head.cx, client_head.bottom, bottom)
    owner_line = lifeline(c, "owner-line", owner_head.cx, owner_head.bottom, bottom)
    calls = [
        ("open", "open, seq 0, contract identity", "opened", "ok, session frame size"),
        ("step-a", "step, seq 1, receipt of response 0", "result-a", "ok, result of step 1"),
        ("step-b", "step, seq 2, receipt of response 1", "result-b", "ok, result of step 2"),
        ("close", "close, seq 3, receipt of response 2", "closed", "ok, session closed"),
    ]
    for (request, request_label, response, response_label), box in zip(calls, boxes, strict=True):
        middle = box.y + box.h / 2
        message(c, request, client_line, owner_line, middle - 30, request_label, "client-line", "owner-line", "lapis")
        message(c, response, owner_line, client_line, middle + 50, response_label, "owner-line", "client-line")
    c.height = (
        note(
            c,
            "boundary",
            bottom + 26,
            "AFTER A FAILURE",
            "After owner_failure or a broken connection without a reply, the last step is possibly "
            "executed. End the session. A new request in another opening can repeat the effect. "
            "Check the application record first. A start alone does not prove completion.",
        ).bottom
        + 40
    )
    c.nodes["canvas"].box = Box(0, 0, c.width, c.height)
    return c


SEGMENT = Style("sans", 27, 700, color="on_accent")
SEGMENT_NOTE = Style("sans", 24, 600, color="on_accent")
CELL = Style("sans", 25, 600, color="ink")
CELL_YES = Style("sans", 25, 700, color="turquoise")
CELL_NO = Style("sans", 25, 600, color="muted")
CELL_HEAD = Style("sans", 24, 700, color="lapis")


def _finish(c: Canvas, bottom: float) -> Canvas:
    c.height = bottom + 40
    c.nodes["canvas"].box = Box(0, 0, c.width, c.height)
    return c


def ncp2_frame() -> Canvas:
    """The four parts of one NCP 2 frame and what a receiver checks."""
    c = Canvas(
        "ncp2-frame",
        WIDTH,
        1400,
        "One NCP 2 frame",
        "A frame has a 12-byte header, padded JSON, attachments and a 32-byte digest or authentication code. Verify the digest before parsing the message. "
        f"NCP 2 is UNRELEASED. {NOT_CERTIFICATION}",
    )
    y = header(c, "NCP 2 FRAME", "Every message is one frame with its own fingerprint")
    parts = [
        ("frame-header", "Header", "12 bytes", 246, "lapis", "byte 0"),
        ("frame-json", "JSON text", "J bytes", 492, "turquoise", "12"),
        ("frame-attachments", "Attachments", "A bytes", 492, "turquoise", "12 + J"),
        ("frame-digest", "Digest", "32 bytes", 248, "bronze", "12 + J + A"),
    ]
    x = MARGIN
    bar_y = y + 62
    segments = []
    for name, title, size, width, color, offset in parts:
        c.text(x + 4, bar_y - 16, offset, SMALL)
        box = c.node(name, Box(x, bar_y, width, 112))
        c.shape("rect", x=x, y=bar_y, w=width, h=112, rx=10, fill=color)
        c.text(x + width / 2, bar_y + 50, title, SEGMENT, anchor="middle", container=name)
        c.text(x + width / 2, bar_y + 88, size, SEGMENT_NOTE, anchor="middle", container=name)
        segments.append(box)
        x += width + 6
    cards = card_row(
        c,
        bar_y + 112 + 90,
        [
            dict(
                name="frame-header-card",
                title="Header",
                number="1",
                body="The magic bytes NCP and 2, then J and A as 32-bit lengths. The receiver "
                "compares the frame size, 44 + J + A, with the session's limit before it reads on.",
            ),
            dict(
                name="frame-json-card",
                title="JSON text",
                number="2",
                accent="turquoise",
                body="A request names its session, its number, the operation, the response "
                "before it, and a body. A response names its request, an outcome, and a code.",
            ),
            dict(
                name="frame-attachments-card",
                title="Attachments",
                number="3",
                accent="turquoise",
                body="Binary arrays can hold cell numbers and spike times. Each starts at a "
                "multiple of 8 bytes from the frame start. Check the type and byte order.",
            ),
            dict(
                name="frame-digest-card",
                title="Digest",
                number="4",
                accent="bronze",
                body="SHA-256 over all preceding bytes, or HMAC-SHA-256 with a key. The next "
                "request acknowledges an accepted reply by this identity.",
            ),
        ],
    )
    for segment, layout, (name, *_rest) in zip(segments, cards, parts, strict=True):
        middle = segment.bottom + 45
        c.connector(
            f"{name}-explained",
            [(segment.cx, segment.bottom), (segment.cx, middle), (layout.box.cx, middle), (layout.box.cx, layout.box.y)],
            name,
            f"{name}-card",
            "muted",
        )
    bottom = note(
        c,
        "frame-why",
        cards[0].box.bottom + 34,
        "WHY ONE FINGERPRINT",
        "Check the digest before parsing the text. A mismatch stops the frame. The argument assumes "
        "that all changes are detected. Only an unauthenticated, protected pipe or Unix socket may "
        "omit the comparison. The handshake limit is 64\u00a0KiB. The session limit is 64\u00a0KiB to 64\u00a0MiB. The default is 1\u00a0MiB.",
    ).bottom
    return _finish(c, bottom)


def ncp2_outcomes() -> Canvas:
    """The four outcomes of a response and what happens when something goes wrong."""
    c = Canvas(
        "ncp2-outcomes",
        WIDTH,
        1800,
        "What an NCP 2 response tells the client",
        "Each reply is ok, declined, rejected or ended. Eight examples distinguish a failed delivery "
        "from a step that never started. Only the last call in a session can remain uncertain. "
        f"NCP 2 is UNRELEASED. {NOT_CERTIFICATION}",
    )
    y = header(c, "NCP 2 OUTCOMES", "What can a client conclude about a step?")
    outcomes = card_row(
        c,
        y + 10,
        [
            dict(
                name="outcome-ok",
                title="ok",
                subtitle="It ran once",
                accent="turquoise",
                body="The owner ran the request once. The body is its result. Only close ends the session here.",
            ),
            dict(
                name="outcome-declined",
                title="declined",
                subtitle="It never runs",
                accent="turquoise",
                body="The owner admitted the request but took no action. It kept the reply. The client can continue.",
            ),
            dict(
                name="outcome-rejected",
                title="rejected",
                subtitle="Frame not admitted",
                body="For open, try a corrected opening. For a step, stop. A previous copy could have run.",
            ),
            dict(
                name="outcome-ended",
                title="ended",
                subtitle="The session is over",
                accent="pomegranate",
                body="The session cannot continue. The code says whether the request ran, did not "
                "run, or possibly ran.",
            ),
        ],
    )
    label_y = outcomes[0].box.bottom + 66
    c.text(MARGIN, label_y, "WHEN SOMETHING GOES WRONG", EYEBROW)
    events = [
        ("event-damaged", "Bad frame", "The owner discards it. A notice without a request "
         "name needs a matching chain to rule out a start."),
        ("event-lost", "A reply is lost", "On Zenoh the client can send the same bytes "
         "again. On a broken pipe it must stop."),
        ("event-twice", "A step arrives twice", "While the owner holds its reply, an exact "
         "copy gets that reply again. No second start."),
        ("event-late", "A late copy", "Once the same opening admits a later request, "
         "the owner rejects the copy. The first one may have run."),
        ("event-failure", "Application error", "After owner_failure the client cannot tell "
         "whether the application began the step."),
        ("event-restart", "The owner restarts", "It can lose its reply. A new opening needs "
         "a fresh nonce. A fresh request could repeat the action."),
        ("event-stop", "Planned stop", "A shutdown reply bound to the step rules out a start. "
         "Silence alone cannot do this."),
        ("event-broken", "The connection breaks", "End the session. A step with no answer "
         "possibly ran. Reconcile the state before continuing."),
    ]
    first = card_row(
        c,
        label_y + 26,
        [dict(name=n, title=t, body=b, accent="lapis") for n, t, b in events[:4]],
    )
    second = card_row(
        c,
        first[0].box.bottom + 28,
        [
            dict(name=n, title=t, body=b, accent="lapis" if n == "event-stop" else "pomegranate")
            for n, t, b in events[4:]
        ],
    )
    bottom = note(
        c,
        "outcome-boundary",
        second[0].box.bottom + 34,
        "POSSIBLY EXECUTED",
        "In a session, at most one call can be possibly executed, and it is always the last one. "
        "This assumes a single owner, valid frames and fresh openings (section 7.7). "
        "A new request can repeat an action. Check the application record before you continue.",
    ).bottom
    return _finish(c, bottom)


def ncp2_transcript() -> Canvas:
    """Write-ahead transcripts and the hash chain that a verifier checks."""
    c = Canvas(
        "ncp2-transcript",
        WIDTH,
        1500,
        "An NCP 2 transcript and its hash chain",
        "A program records each frame before it sends it. Requests and responses name each other by digest, so a session forms one hash chain that a verifier checks. A transcript does not show who produced the frames. "
        f"NCP 2 is UNRELEASED. {NOT_CERTIFICATION}",
    )
    y = header(c, "NCP 2 TRANSCRIPT", "What does a complete record show?")
    steps = card_row(
        c,
        y + 10,
        [
            dict(
                name="transcript-record",
                number="1",
                title="Record first",
                body="The program writes each frame to its transcript before it sends it, and "
                "each received frame once it has arrived whole.",
            ),
            dict(
                name="transcript-chain",
                number="2",
                title="One chain",
                accent="turquoise",
                body="After open, each admitted request names the preceding reply. Each reply "
                "in this example names its request.",
            ),
            dict(
                name="transcript-check",
                number="3",
                title="Check afterwards",
                accent="bronze",
                body="Check the digests, numbers, acknowledgements and record chain. Keep a "
                "trusted copy of the final identity. A send record cannot prove delivery.",
            ),
        ],
    )
    frames = [
        ("chain-open", "request 0", "open"),
        ("chain-r0", "response 0", "ok"),
        ("chain-s1", "request 1", "step"),
        ("chain-r1", "response 1", "ok"),
        ("chain-s2", "request 2", "step"),
        ("chain-r2", "response 2", "ok"),
        ("chain-close", "request 3", "close"),
        ("chain-r3", "response 3", "ok"),
    ]
    width, gap, height = 290, (WIDTH - 2 * MARGIN - 4 * 290) / 3, 104
    first_top = steps[0].box.bottom + 110
    second_top = first_top + height + 84
    c.text(MARGIN, first_top - 30, "THE FRAMES OF ONE SESSION, IN ORDER", EYEBROW)
    boxes = []
    for index, (name, upper, lower) in enumerate(frames):
        x = MARGIN + (index % 4) * (width + gap)
        top = first_top if index < 4 else second_top
        request = upper.startswith("request")
        box = c.node(name, Box(x, top, width, height))
        c.shape("rect", x=x, y=top, w=width, h=height, rx=12, fill="tint" if request else "card",
                stroke="lapis" if request else "turquoise", stroke_width=3)
        c.text(x + width / 2, top + 42, upper, SMALL, anchor="middle", container=name)
        c.text(x + width / 2, top + 80, lower, TITLE_NARROW, anchor="middle", container=name)
        boxes.append(box)
    for index, ((a_name, *_), (b_name, *_), a, b) in enumerate(zip(frames, frames[1:], boxes, boxes[1:])):
        if index == 3:
            middle = a.bottom + 42
            points = [(a.cx, a.bottom), (a.cx, middle), (b.cx, middle), (b.cx, b.y)]
        else:
            points = [(a.right, a.cy), (b.x, b.cy)]
        c.connector(f"{a_name}-{b_name}", points, a_name, b_name, "muted", width=3)
    bottom = note(
        c,
        "transcript-boundary",
        boxes[-1].bottom + 50,
        "WHAT A TRANSCRIPT SHOWS",
        "A recorder shows attempted sends and received frames, in order. Transcripts are not signed. "
        "A valid keyed chain shows that a key holder wrote it. It does not distinguish the two "
        "holders or establish that a neural simulation produced the numbers. Check the original "
        "cell and time records too. Keep separate evidence for each opening, even if session names match.",
    ).bottom
    return _finish(c, bottom)


def ncp2_bindings() -> Canvas:
    """The links that carry NCP 2 frames, and the stream and rounds patterns."""
    c = Canvas(
        "ncp2-bindings",
        WIDTH,
        1700,
        "NCP 2 links, streams, and rounds",
        "Choose a carrier before opening: pipes, Unix sockets, TCP, Zenoh or Rust shared memory. Streams report gaps. Rounds, checked calls and local scheduling solve different coordination problems. "
        f"NCP 2 is UNRELEASED. {NOT_CERTIFICATION}",
    )
    y = header(c, "NCP 2 LINKS", "One frame format with different delivery rules")
    links = card_row(
        c,
        y + 10,
        [
            dict(name="link-pipe", title="Pipe pair", subtitle="Child process",
                 body="The owner runs as a child process and speaks on its standard input and "
                 "output. The simplest local link."),
            dict(name="link-unix", title="Unix socket", subtitle="One computer",
                 body="One session per connection. File permissions restrict who can connect. Separate threads must not advance one world without coordination."),
            dict(name="link-tcp", title="TCP", subtitle="Trusted network",
                 body="Between computers on a network that you trust, or with TLS on both sides "
                 "in the Python SDK. A client timeout does not cancel a remote start."),
            dict(name="link-zenoh", title="Zenoh", subtitle="Lossy or open network", accent="turquoise",
                 body="A client can repeat a query. An owner that still holds the kept response "
                 "returns it. Configure mutual TLS and access control on both sides."),
        ],
    )
    patterns = card_row(
        c,
        links[0].box.bottom + 40,
        [
            dict(name="pattern-streams", title="Streams", subtitle="Live data", accent="turquoise",
                 body="A publisher numbers its messages, and each names the one before. "
                 "With prior state, a subscriber can detect a gap at the next message. It can miss a lost tail."),
            dict(name="pattern-rounds", title="Rounds", subtitle="Many agents, one world", accent="bronze",
                 body="Many agents share one owner. Each round applies their requests in a fixed "
                 "order. The owner makes a common round record. Delivery can still fail."),
        ],
    )
    options = card_row(
        c,
        patterns[0].box.bottom + 40,
        [
            dict(name="link-shared", title="iceoryx2", subtitle="Shared memory in Rust",
                 body="Use a fresh private service for one pair on one host. Choose an eligible route before open. Never move a pending call to another link."),
            dict(name="pattern-checked", title="Checked calls", subtitle="One bounded queue", accent="turquoise",
                 body="Both peers must agree to the checks. The owner tests its own lease before a start. A lease does not bound completion time."),
            dict(name="pattern-topology", title="Local scheduling", subtitle="Kernels, then worlds", accent="bronze",
                 body="Give each mutable simulator one owner. Wait for every kernel before advancing the worlds. A failure cannot undo earlier starts."),
        ],
    )
    bottom = note(
        c,
        "links-dependencies",
        options[0].box.bottom + 34,
        "SMALL BY DESIGN",
        "The Python core uses only the standard library. Both SDKs provide channels in memory "
        "and a transcript tap. Zenoh is optional. Choose a link before opening. A new link cannot "
        "recover a missing reply or prove that an earlier step did not run.",
    ).bottom
    return _finish(c, bottom)


def ncp2_loop() -> Canvas:
    """Spiking controllers in NEST fly CREBAIN drones over NCP 2, with the result of 12 November 2026."""
    c = Canvas(
        "ncp2-loop",
        WIDTH,
        1500,
        "Spiking controllers in NEST fly simulated drones over NCP 2",
        "A loop host runs spiking controllers in NEST and CREBAIN worlds, each with its own NCP 2 session. Three controllers flew five drones in two worlds to within 2.6 cm of their targets, and the check confirmed all 2,400 controller responses. "
        f"NCP 2 is UNRELEASED. {NOT_CERTIFICATION}",
    )
    y = header(c, "NCP 2 CLOSED LOOP", "Spiking controllers in NEST fly simulated drones, step by step")
    gap = 230
    row = card_row(
        c,
        y + 10,
        [
            dict(name="loop-controllers", title="Controllers", subtitle="Spiking neurons in NEST", accent="turquoise",
                 body="N programs, one session each. Each receives the latest estimate of its drones "
                 "and proposes their accelerations."),
            dict(name="loop-host", title="Loop host", subtitle="crebain-ncp-loop",
                 body="First all controllers, at the same time, then all worlds. One transcript for "
                 "each session."),
            dict(name="loop-worlds", title="Worlds", subtitle="CREBAIN simulator", accent="bronze",
                 body="K programs with 1 to 3 drones each. A world refuses actions computed from "
                 "another state."),
        ],
        gap=gap,
    )
    controllers, host, worlds = (layout.box for layout in row)
    upper, lower = host.y + host.h * 0.30, host.y + host.h * 0.72
    c.connector("loop-host-controllers", [(host.x, upper), (controllers.right, upper)], "loop-host", "loop-controllers", "lapis")
    c.connector("loop-controllers-host", [(controllers.right, lower), (host.x, lower)], "loop-controllers", "loop-host", "turquoise")
    c.connector("loop-host-worlds", [(host.right, lower), (worlds.x, lower)], "loop-host", "loop-worlds", "turquoise")
    c.connector("loop-worlds-host", [(worlds.x, upper), (host.right, upper)], "loop-worlds", "loop-host", "lapis")
    for x, top_label, bottom_label in (
        (controllers.right + 16, ["estimate,", "state digest"], ["accelerations,", "response"]),
        (host.right + 16, ["estimate,", "state digest"], ["accelerations,", "identities"]),
    ):
        for index, line in enumerate(top_label):
            c.text(x, upper - 54 + index * 28, line, SMALL)
        for index, line in enumerate(bottom_label):
            c.text(x, lower + 42 + index * 28, line, SMALL)
    results = card_row(
        c,
        host.bottom + 60,
        [
            dict(name="loop-result-drones", number="1", title="Drones reach their targets", accent="turquoise",
                 body="One controller flew one drone, and three controllers flew five drones in two "
                 "worlds. Each drone started 7.3 to 15.6\u00a0m from its target and ended within 2.6\u00a0cm, "
                 "after 600 steps of 20\u00a0ms."),
            dict(name="loop-result-check", number="2", title="Every action checked", accent="lapis",
                 body="The offline check confirmed all 2,400 controller responses: each applied "
                 "once, from the state it answered, to the drones it named."),
            dict(name="loop-result-repeat", number="3", title="The same again", accent="bronze",
                 body="Repeating the one-drone run gave the same results, including its final state digest. NEST ran on "
                 "one thread with a fixed seed."),
        ],
    )
    bottom = note(
        c,
        "loop-limits",
        results[0].box.bottom + 34,
        "LIMITS",
        "CREBAIN d0a3c28 and NCP 9e0696b, 12\u00a0November\u00a02026. NEST 3.10 ran a minimal controller on one laptop. "
        "These historical results do not test a later SDK, a physical drone, safety or real-time control.",
    ).bottom
    return _finish(c, bottom)


def ncp2_why() -> Canvas:
    """The guarantees that a closed loop needs, built into NCP 2, and the call time."""
    c = Canvas(
        "ncp2-why",
        WIDTH,
        1500,
        "What the tested programs do",
        "A table compares NCP 2 with gRPC, ZeroMQ, Zenoh, and HTTP/1.1. These programs ran on one machine. Different links and options can change the order. "
        f"NCP 2 is UNRELEASED. {NOT_CERTIFICATION}",
    )
    y = header(c, "WHY NCP 2", "Which checks did the test programs include?")
    intro_bottom = lines_at(
        c,
        MARGIN,
        y + 20,
        "Built in means available in the tested program. Not built in describes that control only. "
        "Applications can add the same rules to another carrier. A new request can repeat an action.",
        BODY,
        WIDTH - 2 * MARGIN,
    )
    columns = [
        ("System", 196),
        ("At most one start per step request", 250),
        ("Reports a possible start after failure", 250),
        ("Digest on each frame", 250),
        ("Rules for a record checker", 250),
        ("Small call, Rust\u00a0·\u00a0Python", 300),
    ]
    # Pull only the named historical configurations, never a minimum over links.
    path = ROOT / "benchmarks/comparison/results-6/analysis.json"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    expected = (ROOT / "benchmarks/timing.sha256").read_text().splitlines()
    if f"{digest}  comparison/results-6/analysis.json" not in expected:
        raise ValueError("unreviewed comparison data")
    results = json.loads(path.read_bytes())["configurations"]

    def calls(rust: str | None, python: str) -> str:
        def value(arm):
            if arm is None:
                return "not measured"
            return f"{results[arm + '-n0']['statistic_us']:.1f} µs"

        return f"{value(rust)} · {value(python)}"

    rows = [
        ("NCP 2", True, calls("ncp2-rust-rust-pipe", "ncp2-python-python-pipe")),
        ("gRPC", False, calls("grpc-rust-unix", "grpc-python-unix")),
        ("ZeroMQ", False, calls(None, "zmq-python-ipc")),
        ("Zenoh", False, calls("zenoh-rust-tcp", "zenoh-python-tcp")),
        ("HTTP/1.1", False, calls(None, "http-python-tcp")),
    ]
    top = intro_bottom + 24
    head_h, row_h = 116, 64
    x = MARGIN
    for index, (title, width) in enumerate(columns):
        name = f"why-head-{index}"
        c.node(name, Box(x, top, width, head_h))
        c.shape("rect", x=x, y=top, w=width, h=head_h, rx=8, fill="note")
        lines = wrap(title, CELL_HEAD, width - 28)
        base = top + head_h / 2 - (len(lines) - 1) * 14 + 8
        for line_index, line in enumerate(lines):
            c.text(x + 14, base + line_index * 28, line, CELL_HEAD, container=name)
        x += width
    for row_index, (system, built_in, time) in enumerate(rows):
        row_y = top + head_h + 8 + row_index * (row_h + 6)
        x = MARGIN
        for index, (_, width) in enumerate(columns):
            name = f"why-{row_index}-{index}"
            c.node(name, Box(x, row_y, width, row_h))
            fill = "tint" if built_in else "card"
            c.shape("rect", x=x, y=row_y, w=width, h=row_h, rx=6, fill=fill)
            if index == 0:
                value, style = system, CELL if not built_in else Style("sans", 25, 700, color="lapis")
            elif index == len(columns) - 1:
                value, style = time, CELL
            else:
                value, style = ("Built in", CELL_YES) if built_in else ("Not built in", CELL_NO)
            c.text(x + 14, row_y + 41, value, style, container=name)
            x += width
    table_bottom = top + head_h + 8 + len(rows) * (row_h + 6)
    bottom = note(
        c,
        "why-notes",
        table_bottom + 28,
        "HOW TO READ IT",
        [
            "Comparison 6, c07127c. Median of three block medians on one laptop, no spikes. NCP 2 used a pipe, "
            "gRPC a Unix socket, ZeroMQ local IPC, Zenoh and HTTP/1.1 loopback TCP. These are not matched services.",
            "At 1,788 spikes, plain HTTP beat the Python pipe in two of three blocks. H5 required the pipe "
            "to win every block against HTTP and both gRPC links. It did not test ZeroMQ.",
            "In a separate test of NEST 3.10 and MUSIC 1.2.1, only the single-thread runs matched every "
            "recorded spike. No NCP frames traveled on that link.",
        ],
    ).bottom
    return _finish(c, bottom)


# ─────────────────── NCP 2: verdicts, owner checks, and lockstep ───────────────────
# The codes and the revision come from spec/ncp2-rules.json, so a stale figure fails the check.

NCP2_RULES = json.loads((ROOT / "spec" / "ncp2-rules.json").read_text(encoding="utf-8"))
NCP2_UNRELEASED = f"NCP 2 is UNRELEASED. {NOT_CERTIFICATION}"
CHIP_H, CHIP_PITCH, GROUP_GAP = 46, 54, 44


def code_chip(c: Canvas, name: str, x: float, y: float, w: float, text: str, color: str, parent: str) -> None:
    """One code in a rounded box."""
    c.node(name, Box(x, y, w, CHIP_H), parent)
    c.shape("rect", x=x, y=y, w=w, h=CHIP_H, rx=10, fill="tint", stroke=color, stroke_width=2)
    c.text(x + 16, y + 31, text, CELL, container=name)


def verdict_groups():
    """The three columns of the verdict map, from spec/ncp2-rules.json (members client and open)."""
    codes = NCP2_RULES["codes"]

    def of(client, outcome, opening=False):
        return [e["code"] for e in codes
                if e["client"] == client and e["outcome"] == outcome and bool(e.get("open")) == opening]

    star = lambda names: [n + " *" if n in ("bad_frame", "shutdown") else n for n in names]  # noqa: E731
    return {
        "yes": [("ok", ["ok"]), ("ended", of("yes", "ended"))],
        "no": [("declined", of("no", "declined")), ("ended", star(of("no", "ended"))),
               # A rejected open leaves no session, whatever its code (rule 7.1.4).
               ("rejected, in reply to open", of("no", "rejected", True) + ["any other code"])],
        "unknown": [("rejected, in reply to another request", of("unknown", "rejected")),
                    ("ended", of("unknown", "ended") + ["a code that the client does not know"]),
                    ("local events", [e["code"] for e in NCP2_RULES["local_codes"]])],
    }


def chips_height(groups, per_row, wide):
    total = 0
    for _, names in groups:
        rows = sum(1 if n in wide else 0 for n in names) + -(-sum(1 for n in names if n not in wide) // per_row)
        total += 18 + rows * CHIP_PITCH - (CHIP_PITCH - CHIP_H) + GROUP_GAP
    return total - GROUP_GAP + 26


def ncp2_verdicts():
    """Every code and local event in its verdict: executed, not executed, possibly executed."""
    c = Canvas(
        "ncp2-verdicts", WIDTH, 1500,
        "What each NCP 2 answer lets the client conclude",
        "Three columns sort every outcome, code, and local event by the client's verdict: executed, "
        "not executed, or possibly executed. The codes come from spec/ncp2-rules.json. " + NCP2_UNRELEASED,
    )
    y = header(c, "NCP 2 VERDICTS", "What does the client know about a start?", f"REVISION {NCP2_RULES['revision']}")
    groups = verdict_groups()
    wide = {"a code that the client does not know"}
    columns = [
        dict(key="yes", name="verdict-yes", x=MARGIN, w=330, per_row=1, accent="turquoise",
             title="Executed", subtitle="It ran once",
             body="The operation started once. This does not prove durable effects."),
        dict(key="no", name="verdict-no", x=MARGIN + 330 + 32, w=470, per_row=1, accent="lapis",
             title="Not executed", subtitle="It never runs",
             body="The owner did not execute the request, and it never will."),
        dict(key="unknown", name="verdict-unknown", x=MARGIN + 330 + 32 + 470 + 32, w=632, per_row=2,
             accent="pomegranate", title="Possibly executed", subtitle="The start is uncertain",
             body="The client cannot know. At most one request of a session ends here, and it is the last one."),
    ]
    top = y + 10
    for col in columns:
        col["extra"] = chips_height(groups[col["key"]], col["per_row"], wide)
    def arguments(col, **more):
        return dict(title=col["title"], body=col["body"], accent=col["accent"], subtitle=col["subtitle"],
                    extra=col["extra"], **more)
    offset = max(card(c, col["name"], col["x"], top, col["w"], **arguments(col, measure_only=True))[1] for col in columns)
    body_lines = max(len(wrap(col["body"], BODY, col["w"] - 52)) for col in columns)
    height = max(card(c, col["name"], col["x"], top, col["w"], **arguments(col, rule_offset=offset, measure_only=True))[0]
                 + (body_lines - len(wrap(col["body"], BODY, col["w"] - 52))) * LINE for col in columns)
    bottom = top
    for col in columns:
        layout = card(c, col["name"], col["x"], top, col["w"], **arguments(col, h=height, rule_offset=offset))
        yy = top + offset + 38 + body_lines * LINE + 8      # the same start in every column
        inner, gap = layout.body_width, 12
        each = (inner - (col["per_row"] - 1) * gap) / col["per_row"]
        for label, names in groups[col["key"]]:
            c.text(layout.body_x, yy, label, SMALL, container=col["name"])
            row_y, slot = yy + 18, 0
            for name in names:
                node = f"{col['name']}-{label.split(',')[0].split()[0]}-{name.replace(' *', '').replace(' ', '-')}"
                if name in wide:
                    if slot:
                        row_y, slot = row_y + CHIP_PITCH, 0
                    code_chip(c, node, layout.body_x, row_y, inner, name, col["accent"], col["name"])
                    row_y += CHIP_PITCH
                    continue
                code_chip(c, node, layout.body_x + slot * (each + gap), row_y, each, name, col["accent"], col["name"])
                slot += 1
                if slot == col["per_row"]:
                    row_y, slot = row_y + CHIP_PITCH, 0
            if slot:
                row_y += CHIP_PITCH
            yy = row_y - (CHIP_PITCH - CHIP_H) + GROUP_GAP
        bottom = max(bottom, layout.box.bottom)
    bottom = note(
        c, "verdict-reading", bottom + 34, "HOW TO READ IT",
        [
            "A client acts on the outcome first and on the code second. After a code that it does not "
            "know: rejected means that the frame was not admitted, declined means that the request never "
            "executes, and ended means possibly executed.",
            "A rejected open leaves no session. A delayed copy of that open can still open one later "
            "(rule 7.1.8), but the client is not in it.",
            "* In a response that names no request, bad_frame and shutdown count as not executed only "
            "on a byte stream when the body binds the response to the client's chain. Zenoh ignores such unnamed replies.",
        ],
    ).bottom
    return _finish(c, bottom)


def ncp2_lockstep():
    """Scenario 1 of finding D1: a delayed step, a recovery, and a copy of the first open."""
    c = Canvas(
        "ncp2-lockstep", WIDTH, 2000,
        "Lockstep recovery: a delayed step and a copy of open",
        "A step is delayed, the client recovers in a new session, and a copy of the first open arrives. "
        "With a session name as holder, the late step ran after the verdict that it did not. With an "
        "opening as holder, it is declined. " + NCP2_UNRELEASED,
    )
    y = header(c, "NCP 2 LOCKSTEP", "A lost step gets a true verdict, or none",
               f"REVISION {NCP2_RULES['revision']}")
    notes_x = 900
    notes_w = WIDTH - MARGIN - notes_x
    client_head = card(c, "client", MARGIN, y + 6, 300, "Client", subtitle="Steps the world").box
    owner_head = card(c, "owner", 560, y + 6, 300, "Owner", subtitle="Keeps one clock", accent="turquoise").box
    explanations = [
        ("1", "A step is on its way", "lapis", None,
         "The client sends step s for tick 42 in its first opening. No response arrives in time. "
         "The call ends: s possibly ran."),
        ("2", "Recover in a new session", "turquoise", 352,
         "The client opens a new session. The open response reports the clock and takes nothing. "
         "A take request, which acknowledges that response, makes the new opening the holder and "
         "returns tick 41 in the same history with the same state identity. No start intervened. The client concludes that s did not run."),
        ("3", "A copy of the first open", "pomegranate", None,
         "A party on the path sends the first open again, on a third connection. The owner accepts "
         "it as a third opening, with the same session name and a new nonce."),
        ("4", "The delayed step arrives", "pomegranate", None,
         "Step s reaches the first opening, whose owner still waits for its next request. What "
         "happens depends on what the holder is."),
    ]
    boxes = []
    cursor = owner_head.bottom + 30
    for number, title, accent, height, body in explanations:
        layout = card(c, f"step-{number}", notes_x, cursor, notes_w, title, body, number=number, accent=accent, h=height)
        boxes.append(layout.box)
        cursor = layout.box.bottom + 14
    bottom = cursor + 10
    client_line = lifeline(c, "client-line", client_head.cx, client_head.bottom, bottom)
    owner_line = lifeline(c, "owner-line", owner_head.cx, owner_head.bottom, bottom)
    # 1. The step leaves the client and waits in the network.
    middle = boxes[0].cy
    delayed = pill(c, "s-delayed", 470, middle - 19, "DELAYED", "pomegranate")
    c.connector("s-sent", [(client_line.right, middle), (delayed.x, middle)], "client-line", "s-delayed", "lapis")
    c.text((client_line.right + delayed.x) / 2, middle - 16, "step s, tick 42",
           Style("sans", 25, 600, color="ink"), anchor="middle")
    # 2. The recovery: open reports, take takes.
    middle = boxes[1].cy
    message(c, "open-2", client_line, owner_line, middle - 120, "open, a new session", "client-line", "owner-line", "lapis")
    message(c, "report-2", owner_line, client_line, middle - 40, "ok, report: tick 41, term 7", "owner-line", "client-line")
    message(c, "take-2", client_line, owner_line, middle + 40, "take, term 7", "client-line", "owner-line", "lapis")
    message(c, "taken-2", owner_line, client_line, middle + 120, "ok, final: tick 41, term 8", "owner-line", "client-line")
    # 3. The copy of the first open, and 4. the delayed step, arrive from the network.
    for name, label, box in (("copy", "COPY OF THE FIRST OPEN", boxes[2]), ("arrives", "STEP s ARRIVES", boxes[3])):
        middle = box.cy
        source = pill(c, f"{name}-pill", client_line.right + 26, middle - 19, label, "pomegranate")
        c.connector(name, [(source.right, middle), (owner_line.x, middle)], f"{name}-pill", "owner-line", "pomegranate")
    label_y = bottom + 70
    c.text(MARGIN, label_y, "WHEN THE DELAYED STEP ARRIVES", EYEBROW)
    results = card_row(
        c, label_y + 26,
        [
            dict(name="before", title="The holder is a session name", subtitle="Until revision 4",
                 accent="pomegranate",
                 body="The copy of open made the session name the holder again. Step s ran, and the "
                      "world moved to tick 42. The verdict that s did not run was false."),
            dict(name="after", title="Only a take takes the ticks", subtitle="From revision 6",
                 accent="turquoise",
                 body="The second opening took the ticks with its take, and the copy of open took "
                      "nothing. Step s is declined and never runs. The verdict stays true."),
        ],
    )
    bottom = note(
        c, "lockstep-boundary", results[0].box.bottom + 34, "WHAT A COPY CAN STILL DO",
        "A copy of open can read the clock. Only a take that acknowledges its own opening can acquire the ticks. "
        "Keep the history only if the checkpoint accounts for every start through restart, including failed steps and steps already in flight. "
        "Otherwise draw a fresh history and give no verdict. The Lean model assumes safe restarts. It does not verify storage.",
    ).bottom
    return _finish(c, bottom)


def ladder_rows():
    """The checks of rules 7.3.1 to 7.3.10. The codes of each rule come from spec/ncp2-rules.json."""
    by_rule = {}
    for entry in NCP2_RULES["codes"]:
        by_rule.setdefault(entry["rule"], {}).setdefault(entry["outcome"], []).append(entry["code"])

    def codes(number):
        found = by_rule.get(f"7.3.{number}", {})
        return "; ".join(f"{outcome}: {', '.join(names)}" for outcome, names in found.items())

    return [
        (1, "Is the frame bad?", ["byte stream: ended: bad_frame; Zenoh: no answer"], "lapis"),
        (2, "Is ncp not 2?", [codes(2)], "pomegranate"),
        (3, "Does the owner hold no session?",
         ["open with seq 0: check section 7.1", "otherwise " + codes(3)], "muted"),
        (4, "Is it another session?", [codes(4)], "pomegranate"),
        (5, "Is seq equal to high?",
         ["the same request: the kept response again", "another request: " + codes(5)], "muted"),
        (6, "Is seq below high?", [codes(6)], "pomegranate"),
        (7, "Is seq above high + 1?", [codes(7)], "pomegranate"),
        (8, "Has the session ended?", [codes(8)], "pomegranate"),
        (9, "Is ack missing or wrong?", [codes(9)], "pomegranate"),
        (10, "Is it open, or does the owner stop?", [codes(10)], "muted"),
    ]


def ncp2_ladder():
    """Owner rules 7.3.1 to 7.3.13 as one path with an exit at each check."""
    c = Canvas(
        "ncp2-ladder", WIDTH, 2200,
        "The owner's checks for one frame, in order",
        "Thirteen rules in the order of section 7.3. Take the first applicable exit on the right. "
        "With no exit the owner admits the request and keeps "
        "the reply for the latest admission. " + NCP2_UNRELEASED,
    )
    y = header(c, "NCP 2 OWNER RULES", "At the first yes, take the arrow to the right", f"REVISION {NCP2_RULES['revision']}")
    x = MARGIN
    for name, label, color in (("legend-unknown", "reject the frame", "pomegranate"),
                               ("legend-no", "bad frame", "lapis"),
                               ("legend-two", "check which case applies", "muted")):
        x = legend_line(c, name, x, y + 34, label, color)
    check_x, check_w, exit_x = MARGIN, 620, 728
    exit_w = WIDTH - MARGIN - exit_x
    top, previous = y + 70, None
    for number, question, exits, color in ladder_rows():
        h = 62 if len(exits) == 1 else 96
        check, leave = f"check-{number}", f"exit-{number}"
        box = c.node(check, Box(check_x, top, check_w, h))
        c.shape("rect", x=check_x, y=top, w=check_w, h=h, rx=12, fill="card", stroke="lapis", stroke_width=3)
        badge(c, f"{check}-number", check_x + 40, top + h / 2, str(number), "lapis", parent=check)
        c.text(check_x + 78, top + h / 2 + 9, question, TITLE_NARROW, container=check)
        c.node(leave, Box(exit_x, top, exit_w, h))
        c.shape("rect", x=exit_x, y=top, w=exit_w, h=h, rx=12, fill="tint", stroke=color, stroke_width=3)
        for index, line in enumerate(exits):
            base = top + (40 if len(exits) == 1 else 38 + index * 34)
            c.text(exit_x + 22, base, line, CELL, container=leave)
        c.connector(f"leave-{number}", [(box.right, top + h / 2), (exit_x, top + h / 2)], check, leave, color)
        if previous is not None:
            c.connector(f"pass-{number}", [(previous.cx, previous.bottom), (previous.cx, top)],
                        f"check-{number - 1}", check, "turquoise")
        previous, top = box, top + h + 34
    band_h = 70
    c.node("admit", Box(MARGIN, top, WIDTH - 2 * MARGIN, band_h))
    c.shape("rect", x=MARGIN, y=top, w=WIDTH - 2 * MARGIN, h=band_h, rx=10, fill="note")
    c.shape("rect", x=MARGIN, y=top, w=10, h=band_h, rx=5, fill="saffron")
    c.text(MARGIN + 32, top + 44, "11   Admit the request. Release the previous reply. Set high to the new sequence number.",
           CELL, container="admit")
    c.connector("pass-11", [(previous.cx, previous.bottom), (previous.cx, top)], "check-10", "admit", "turquoise")
    top += band_h + 34
    answers = [("ok: the result", "turquoise"), ("declined: unknown_op, body_invalid, conflict", "lapis"),
               ("ended: result_too_large", "turquoise"), ("ended: owner_failure", "pomegranate")]
    layout = card(
        c, "execute", MARGIN, top, WIDTH - 2 * MARGIN, "Decide whether to execute",
        "Check the body without changing application state. An operation can start at most once for this wire request. "
        "A failure after a start cannot become a decline. close and ncp.ping do not call the application.",
        number="12", extra=2 * CHIP_PITCH + 70,
    )
    c.connector("pass-12", [(previous.cx, top - 34), (previous.cx, top)], "admit", "execute", "turquoise")
    each = (layout.body_width - 12) / 2
    for index, (text, color) in enumerate(answers):
        code_chip(c, f"answer-{index}", layout.body_x + (index % 2) * (each + 12), layout.body_y - 8 + (index // 2) * CHIP_PITCH,
             each, text, color, "execute")
    c.text(layout.body_x, layout.body_y - 8 + 2 * CHIP_PITCH + 36,
           "13   The owner keeps the response. After ended, or after close, the session is over.", CELL, container="execute")
    bottom = note(
        c, "ladder-why", layout.box.bottom + 34, "WHY THE ORDER MATTERS",
        "A copy of the last admitted request leaves at check 5 with the kept response, so it never executes "
        "twice. Apart from an open at check 3, no check before check 11 changes any state. For the client, "
        "a rejected request other than "
        "open still means possibly executed: the owner can have lost the session and opened it again.",
    ).bottom
    return _finish(c, bottom)



def ncp2_modules() -> Canvas:
    """Map the application decisions to the owners that can make them."""
    c = Canvas(
        "ncp2-modules", WIDTH, 1600,
        "One writer for each mutable simulator",
        "Two kernels send checked observations to a host. It combines inputs in route order, then steps two worlds. "
        "The next tick needs both replies. A recorder cannot release a command. " + NCP2_UNRELEASED,
    )
    top = header(c, "NCP 2   /   MODULES", "Two kernels drive two worlds, one checked tick at a time") + 10
    height, pitch = 238, 274
    host = card(c, "modules-host", 578, top, 444, "Loop host", [
        "1. Require the right tick, sender and complete time window from both kernels.",
        "2. Apply the gains in plan order. Use the same reply for every route from a kernel.",
        "3. Step each world once. Wait for both results before using their feedback."
    ], subtitle="One barrier before the worlds", h=height + pitch, tint=True).box
    sides = (
        ("Kernel A", "NEST · drive", "Read one neuron and its population once. Both worlds use this observation.",
         "East world", "CREBAIN · one drone", "Combine drive and brake. The wrist label names an axis, not a mechanical joint."),
        ("Kernel B", "NEST · brake and trim", "Run a second process. It can advance at the same time as kernel A.",
         "West world", "CREBAIN · two drones", "Apply all requested axes in one step. The world checks its own state first."),
    )
    for index, (kt, ks, kb, wt, ws, wb) in enumerate(sides):
        y = top + pitch * index
        a, b = f"modules-kernel-{index}", f"modules-world-{index}"
        left = card(c, a, MARGIN, y, 410, kt, kb, h=height, subtitle=ks, accent="turquoise").box
        right = card(c, b, 1138, y, 410, wt, wb, h=height, subtitle=ws, accent="bronze").box
        mid = y + height / 2
        c.connector(f"in-{index}", [(left.right, mid), (host.x, mid)], a, "modules-host", "turquoise")
        c.connector(f"out-{index}", [(host.right, mid), (right.x, mid)], "modules-host", b, "bronze")
        c.text((left.right + host.x) / 2, mid - 20, "counts", SMALL, anchor="middle")
        c.text((host.right + right.x) / 2, mid - 20, "intent", SMALL, anchor="middle")
    row = card_row(c, host.bottom + 40, [
        dict(name="modules-core", title="Each exchange", body="The client tracks one pending request. The owner keeps its last admitted reply."),
        dict(name="modules-channel", title="One selected link", accent="turquoise", body="Choose a link before opening. A timeout does not move a pending call to another link."),
        dict(name="modules-analysis", title="Optional observers", accent="bronze", dashed=True, body="Recorders copy frames. An offline analysis can check a report but cannot issue commands."),
    ])
    bottom = note(c, "modules-fail", row[0].box.bottom + 32, "IF A REQUIRED RESULT IS MISSING",
                  "Stop dispatch. A peer in the same wave may already have started. Keep the evidence. "
                  "A new opening does not undo that start. The application must exclude other writers.").bottom
    return _finish(c, bottom)


def ncp2_export() -> Canvas:
    """Show the two different preimages of a single observed report in R1."""
    c = Canvas("ncp2-export", WIDTH, 1400,
               "Six bits can distinguish the two simulated requests",
               "A low-bit export maps both commands to 36. A dedicated value for the upper limit distinguishes the two. "
               "The recovery rule also needs the west reading. " + NCP2_UNRELEASED)
    y = header(c, "NCP 2   /   OFFLINE EXPORT STUDY", "Two different requests can leave the same six bits")
    c.text(MARGIN, y + 31, "The recorded inhibition is 14. Both drive columns say zero. The body column says +5.0.", LABEL)
    x = (MARGIN + 26, 556, 801, 1082, 1314)
    for xx, text in zip(x, ("Possible stale group", "Request (m/s per s)", "Shifted code", "Low six bits", "Cap-aware label"), strict=True):
        c.text(xx, y + 96, text, CELL_HEAD)
    q = (36, 100)
    for i, label in enumerate(("Body request", "Both drive readings")):
        top = y + 121 + i * 95
        name = f"export-row-{i}"
        c.node(name, Box(MARGIN, top, WIDTH - 2 * MARGIN, 80))
        c.shape("rect", x=MARGIN, y=top, w=WIDTH - 2 * MARGIN, h=80, rx=8, fill="tint" if i else "card")
        for xx, text, style in zip(x, (label, ("−1.4", "+5.0")[i], str(q[i]), str(q[i] % 64),
                                       str(51 if q[i] == 100 else q[i] % 51)),
                                   (CELL, TITLE, CELL, Style("sans", 28, 700, color="pomegranate"),
                                    Style("sans", 28, 700, color="turquoise")), strict=True):
            c.text(xx, top + 50, text, style, container=name)
    row = card_row(c, y + 335, [
        dict(name="export-low", title="Low six bits: 36 or 36", accent="pomegranate",
             body="The analyst cannot tell whether the request was negative or at the positive limit. Both answers fit the report."),
        dict(name="export-fold", title="Reserve the limit: 36 or 51", accent="turquoise",
             body="Use label 51 for the upper limit. Otherwise take the remainder after division by 51. Keep the west reading too."),
    ])
    bottom = note(c, "export-limit", row[0].box.bottom + 32, "WHAT THE PROOF COVERS",
                  "The 561 input pairs describe a simulated axis and four possible export faults, one at a time. "
                  "The actual runs covered 24 pairs per NEST build. This check recovers an intended value, not an action.").bottom
    return _finish(c, bottom)


def ncp2_layouts() -> Canvas:
    """The four routing cases, not four different wire formats."""
    c = Canvas(
        "ncp2-layouts", WIDTH, 1400,
        "Four ways to connect simulation owners",
        "Each kernel supplies one read. A host checks every required input in plan order before a world steps. "
        "A shared read does not advance its source twice. One or two kernels drive one or two worlds. "
        + NCP2_UNRELEASED,
    )
    top = header(c, "NCP 2   /   SIMULATION ROUTES", "Read each kernel once. Step each world once.")
    c.text(MARGIN, top + 26, "Each kernel and world has one writer. Arrows show one tick. Feedback goes to the next tick.", LABEL)
    width, height = (WIDTH - 2 * MARGIN - 32) / 2, 276
    panels = (
        (1, 1, "One to one", "One observation drives one world."),
        (1, 2, "One to many", "Send the same observation to both worlds."),
        (2, 1, "Many to one", "Combine A and B before advancing the world."),
        (2, 2, "Many to many", "Each world combines A and B once."),
    )
    for i, (sources, targets, title, caption) in enumerate(panels):
        x = MARGIN + (i % 2) * (width + 32)
        y = top + 56 + (i // 2) * (height + 28)
        key = f"layout-{i}"
        box = c.node(key, Box(x, y, width, height))
        c.shape("rect", x=x, y=y, w=width, h=height, rx=12, fill="card", stroke="rule", stroke_width=2)
        c.text(x + 24, y + 41, title, TITLE, container=key)
        c.text(box.right - 24, y + 41, f"{sources} : {targets}", CELL_HEAD, anchor="end", container=key)
        c.text(x + 24, y + 247, caption, BODY, container=key)
        host_key, mid = key + "-host", y + 134
        host = c.node(host_key, Box(box.cx - 96, mid - 47, 192, 94), key)
        c.shape("rect", x=host.x, y=host.y, w=host.w, h=host.h, rx=12, fill="tint", stroke="lapis", stroke_width=3)
        c.text(box.cx, mid - 6, "Loop host", CELL_HEAD, anchor="middle", container=host_key)
        c.text(box.cx, mid + 26, "Check A" if sources == 1 else "Check A and B", CELL, anchor="middle", container=host_key)
        for left, count, accent in ((True, sources, "turquoise"), (False, targets, "bronze")):
            for j in range(count):
                label = "Kernel " + "AB"[j] if left else "World " + str(j + 1)
                name = key + "-" + label.replace(" ", "-")
                offset = 0 if count == 1 else (2 * j - 1)
                cy = mid + offset * 41
                side = c.node(name, Box(x + 24 if left else box.right - 190, cy - 30, 166, 60), key)
                c.shape("rect", x=side.x, y=side.y, w=side.w, h=side.h, rx=8, fill="card", stroke=accent, stroke_width=3)
                c.text(side.cx, cy + 9, label, CELL, anchor="middle", container=name)
                a, b = (side.right, host.x) if left else (side.x, host.right)
                stop, bend = mid + offset * 20, (a + b) / 2
                points = [(a, cy), (b, stop)] if not offset else [(a, cy), (bend, cy), (bend, stop), (b, stop)]
                if left:
                    c.connector(name + "-read", points, name, host_key, accent)
                else:
                    c.connector(name + "-step", points[::-1], host_key, name, accent)
    bottom = note(c, "stop", box.bottom + 32, "IF ONE REQUIRED REPLY IS MISSING",
                  "Stop. A world may have advanced. A new session cannot undo that step.").bottom
    return _finish(c, bottom)


def precise_example() -> tuple[int, int, float]:
    """Use the same measured event as the independent RC8 reader."""
    source = ROOT / "benchmarks/nest-campaign/gap-owner/records/owners.jsonl.xz"
    data = source.read_bytes()
    if hashlib.sha256(data).hexdigest() != "03688ee83893ab249a1cf351d760ef1ace1263a582df306a7e1f6715b50c7635":
        raise ValueError("unexpected precise-event archive")
    with lzma.LZMAFile(io.BytesIO(data)) as stream:
        case = json.loads(stream.readline(256 * 1024))
    summary, arms = case["summary"], case["arms"]
    if case["nest"] != "3.10.0" or [summary[k] for k in ("model", "seed", "threads", "interval_ms", "cells")] != [
        "precise", 20261271, 1, 1, 128
    ]:
        raise ValueError("wrong precise-event case")
    reads = arms["stepped"]["spikes"][:9]
    if any(arms[k]["spikes"][:9] != reads for k in ("python", "rust")) or [len(r) for r in reads] != [0] * 8 + [6]:
        raise ValueError("wrong spike reads")
    (event,) = [row for row in reads[-1] if row[0] == 1]
    return event[1], len(reads[-1]), struct.unpack(">d", bytes.fromhex(event[2]))[0]


def ncp2_spike() -> Canvas:
    """Place one recorded event inside its 0.1 ms grid interval."""
    grid, count, offset = precise_example()
    c = Canvas(
        "ncp2-spike", WIDTH, 1200, "A spike before the grid point",
        "The ninth one-millisecond reply included a spike from cell 1. The integer grid step gives 8.6 ms. "
        "Subtract the binary64 offset to get about 8.5638066 ms. The first eight spike reads were empty. "
        + NCP2_UNRELEASED,
    )
    top = header(c, "NCP 2   /   NEST 3.10.0   /   PRECISE SPIKES", "When did cell 1 fire, and when could the host know?")
    c.text(MARGIN, top + 27, "128 cells   ·   Seed 20261271   ·   One NEST thread   ·   0.1 ms grid   ·   1 ms between reads", LABEL)
    y = top + 133
    a, b = 144, WIDTH - 144
    event = b - (b - a) * offset / 0.1
    c.shape("line", x1=a, y1=y, x2=b, y2=y, stroke="muted", width=3)
    c.shape("line", x1=event, y1=y, x2=b, y2=y, stroke="turquoise", width=8)
    for x, step in ((a, grid - 1), (b, grid)):
        label, tick = f"{step / 10:.1f} ms", f"Step {step}"
        c.shape("line", x1=x, y1=y - 18, x2=x, y2=y + 18, stroke="lapis", width=4)
        c.text(x, y - 40, tick, CELL_HEAD, anchor="middle")
        c.text(x, y + 57, label, TITLE, anchor="middle")
    c.shape("circle", cx=event, cy=y, r=12, fill="turquoise")
    c.text(event, y - 40, "Spike", CELL_YES, anchor="middle")
    c.text(event, y + 57, f"{grid * 0.1 - offset:.7f} ms", TITLE, anchor="middle")
    c.text((event + b) / 2, y - 14, f"Offset {offset:.7f} ms", CELL_YES, anchor="middle")
    y += 115
    c.text(MARGIN, y, "Spikes in each 1 ms reply", TITLE_NARROW)
    w = (WIDTH - 2 * MARGIN + 12) / 9 - 12
    for i in range(9):
        x = MARGIN + i * (w + 12)
        name = f"reply-{i + 1}"
        c.node(name, Box(x, y + 25, w, 99))
        c.shape("rect", x=x, y=y + 25, w=w, h=99, rx=8, fill="tint" if i == 8 else "card",
                stroke="turquoise" if i == 8 else "rule", stroke_width=3)
        c.text(x + w / 2, y + 65, f"Reply {i + 1}", CELL_HEAD, anchor="middle", container=name)
        c.text(x + w / 2, y + 102, f"{count} spikes" if i == 8 else "Empty", CELL_YES if i == 8 else SMALL,
               anchor="middle", container=name)
    bottom = note(c, "event-time", y + 152, "READ THE EVENT, NOT ONLY THE TOTAL",
                  "Subtract the offset from the grid time. Keep the cell, step, 64-bit offset and reply number for every spike.").bottom
    return _finish(c, bottom)


DIAGRAMS = {
    "ncp2-layouts": ncp2_layouts,
    "ncp2-spike": ncp2_spike,
    "ncp2-modules": ncp2_modules,
    "ncp2-export": ncp2_export,
    "ncp2-call": ncp2_call,
    "ncp2-frame": ncp2_frame,
    "ncp2-outcomes": ncp2_outcomes,
    "ncp2-transcript": ncp2_transcript,
    "ncp2-bindings": ncp2_bindings,
    "ncp2-loop": ncp2_loop,
    "ncp2-why": ncp2_why,
    "ncp2-verdicts": ncp2_verdicts,
    "ncp2-ladder": ncp2_ladder,
    "ncp2-lockstep": ncp2_lockstep,
}


# ─────────────────────────────── validation ────────────────────────────────

DIAGRAM_OWNERS: dict[str, Path] = {
    "ncp2-layouts": ROOT / "docs" / "NCP-2-NEST.md",
    "ncp2-spike": ROOT / "docs" / "NCP-2-NEST.md",
    "ncp2-modules": ROOT / "docs" / "NCP-2-MODULES.md",
    "ncp2-export": ROOT / "benchmarks" / "route-evidence" / "README.md",
    "ncp2-call": ROOT / "docs" / "NCP-2-GUIDE.md",
    "ncp2-frame": ROOT / "docs" / "NCP-2-GUIDE.md",
    "ncp2-outcomes": ROOT / "docs" / "NCP-2-GUIDE.md",
    "ncp2-transcript": ROOT / "docs" / "NCP-2-GUIDE.md",
    "ncp2-bindings": ROOT / "docs" / "NCP-2-GUIDE.md",
    "ncp2-loop": ROOT / "README.md",
    "ncp2-why": ROOT / "docs" / "NCP-2-GUIDE.md",
    "ncp2-verdicts": ROOT / "docs" / "NCP-2-GUIDE.md",
    "ncp2-ladder": ROOT / "docs" / "NCP-2-GUIDE.md",
    "ncp2-lockstep": ROOT / "docs" / "NCP-2-GUIDE.md",
}

# Exact labels that must survive editorial changes, and retired labels that
# must not return. Contract-derived text keeps each figure on its source.
REQUIRED_TEXT: dict[str, tuple[str, ...]] = {
    "ncp2-layouts": ("One to one", "One to many", "Many to one", "Many to many", "World 2", "Kernel B"),
    "ncp2-spike": ("8.5638066 ms", "Step 86", "Reply 9", "6 spikes"),
    "ncp2-modules": ("Kernel A", "Kernel B", "East world", "West world", "Stop dispatch"),
    "ncp2-export": ("36 or 36", "36 or 51", "561 input pairs", "24 pairs"),
    "ncp2-call": ("receipt of response 0", "possibly executed"),
    "ncp2-frame": ("12 + J + A", "SHA-256"),
    "ncp2-outcomes": ("possibly", "owner_failure"),
    "ncp2-transcript": ("before it sends it", "not signed"),
    "ncp2-bindings": ("kept response", "standard library"),
    "ncp2-loop": ("2,400", "same results"),
    "ncp2-why": ("Built in", "Not built in", "MUSIC"),
    "ncp2-verdicts": ("result_too_large", "session_expired", "local.timeout"),
    "ncp2-ladder": ("kept", "seq_stale", "ack_mismatch"),
    "ncp2-lockstep": ("did not run", "new nonce", "take, term 7"),
}
FORBIDDEN_TEXT: dict[str, tuple[str, ...]] = {}
# Opaque task codes need a definition that a figure cannot give.
GLOBAL_FORBIDDEN = ("B01", "B02", "B03", "X02", "E1", "M1")
EXACTLY_ONCE: dict[str, tuple[str, ...]] = {}


def _local_name(tag) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


# Every public SVG outside docs/diagrams keeps the same direct-view contract.
PLOT_DIR = ROOT / "docs" / "figures" / "ncp2"
OTHER_PUBLIC_SVGS = (
    ROOT / "assets" / "logo-light.svg",
    ROOT / "assets" / "logo-dark.svg",
    ROOT / "assets" / "zoom.svg",
    *(PLOT_DIR / f"ncp2-{name}-{theme['name']}.svg"
      for name in ("architecture", "latency-comparison", "speed-evolution", "reliability-faults",
                   "nest-coupling", "music-trains", "reply-boundaries", "gap-voltage") for theme in THEMES),
)


def accessibility_problems(
    label: str, source: str, allow_doctype: bool = False
) -> list[str]:
    """Apply the direct-view accessibility and resource contract to one SVG."""
    problems = []
    lowered = source.casefold()
    forbidden_items = [
        ("<!entity", "entity declarations are not allowed"),
        ("<?xml-stylesheet", "external XML stylesheets are not allowed"),
        ("@import", "external CSS resource is not allowed"),
    ]
    if not allow_doctype:
        forbidden_items.append(
            ("<!doctype", "document type declarations are not allowed")
        )
    for forbidden, reason in forbidden_items:
        if forbidden in lowered:
            problems.append(f"{label}: {reason}")
    try:
        root = ET.fromstring(source)
    except ET.ParseError as error:
        return problems + [f"invalid XML in {label}: {error}"]
    if _local_name(root.tag) != "svg":
        return problems + [f"{label}: document root is not svg"]
    for attribute in ("width", "height", "viewBox"):
        if not root.get(attribute):
            problems.append(f"{label}: root is missing {attribute}")
    if root.get("role") != "img":
        problems.append(f'{label}: root must have role="img"')
    if root.get("aria-label") is not None:
        problems.append(f"{label}: remove aria-label; aria-labelledby is authoritative")
    titles = [node for node in root if _local_name(node.tag) == "title"]
    descriptions = [node for node in root if _local_name(node.tag) == "desc"]
    if len(titles) != 1 or len(descriptions) != 1:
        return problems + [f"{label}: root needs exactly one direct title and desc"]
    identifiers: dict[str, int] = {}
    fragments = set()
    for node in root.iter():
        if _local_name(node.tag) in {"script", "foreignObject", "image", "a"}:
            problems.append(f"{label}: {_local_name(node.tag)} is not allowed")
        for attribute, value in node.attrib.items():
            local = _local_name(attribute)
            if local.casefold().startswith("on"):
                problems.append(f"{label}: event-handler attributes are not allowed")
            if local == "base":
                problems.append(f"{label}: XML base attributes are not allowed")
            if local == "href":
                if not value.startswith("#") or len(value) == 1:
                    problems.append(f"{label}: external or empty resource reference")
                else:
                    fragments.add(value[1:])
        identifier = node.get("id")
        if identifier:
            identifiers[identifier] = identifiers.get(identifier, 0) + 1
    title_id, desc_id = titles[0].get("id"), descriptions[0].get("id")
    if (
        not title_id
        or not desc_id
        or identifiers.get(title_id) != 1
        or identifiers.get(desc_id) != 1
        or root.get("aria-labelledby", "").split() != [title_id, desc_id]
    ):
        problems.append(f"{label}: aria-labelledby must name direct title then desc")
    title = " ".join("".join(titles[0].itertext()).split())
    description = " ".join("".join(descriptions[0].itertext()).split())
    if not title or len(title.split()) > 10:
        problems.append(f"{label}: title must be nonempty and at most 10 words")
    if not description or len(description.split()) > 55:
        problems.append(f"{label}: desc must be nonempty and at most 55 words")
    if "UNRELEASED" not in description or "certification" not in description.casefold():
        problems.append(
            f"{label}: desc must state UNRELEASED and non-certification status"
        )
    starts = re.findall(r"url\s*\(", source, flags=re.IGNORECASE)
    urls = list(re.finditer(r"url\s*\(\s*([^)]*?)\s*\)", source, flags=re.IGNORECASE))
    if len(urls) != len(starts):
        problems.append(f"{label}: malformed CSS resource reference")
    for match in urls:
        target = match.group(1).strip().strip("\"'")
        if not target.startswith("#") or len(target) == 1:
            problems.append(f"{label}: external or empty CSS resource")
        else:
            fragments.add(target[1:])
    for fragment in sorted(fragments):
        if identifiers.get(fragment) != 1:
            problems.append(f"{label}: resource fragment #{fragment} must resolve once")
    moves = "<animate" in source or "animation:" in source
    if moves and "prefers-reduced-motion: reduce" not in source:
        problems.append(f"{label}: motion has no reduced-motion rule")
    return problems


def contrast_problems(canvas: Canvas) -> list[str]:
    problems = []
    for theme in themes_for(canvas.name):
        for item in canvas.texts:
            container = canvas.nodes.get(item.container or "canvas")
            background = canvas_background(
                canvas, container.name if container else "canvas", theme
            )
            for _, style in item.runs:
                ratio = contrast_ratio(theme[style.color], background)
                if ratio < 4.5:
                    problems.append(
                        f"{canvas.name} {theme['name']}: text {item.content!r} contrast "
                        f"{ratio:.2f}:1 is below 4.5:1"
                    )
    return problems


def canvas_background(canvas: Canvas, name: str, theme: dict) -> str:
    """Return the fill behind a container, from the rendered shape list."""
    if name == "canvas":
        return theme["sheet"]
    box = canvas.nodes[name].box
    fill = None
    for kind, values in canvas.shapes + canvas.overlays:
        if kind == "circle" and values.get("fill") not in (None, "hatch"):
            if (
                abs(values["cx"] - box.cx) < 0.01
                and abs(values["cy"] - box.cy) < 0.01
                and abs(2 * values["r"] - box.w) < 0.01
            ):
                fill = values["fill"]
            continue
        if kind != "rect" or values.get("fill") in (None, "hatch"):
            continue
        if (
            abs(values["x"] - box.x) < 0.01
            and abs(values["y"] - box.y) < 0.01
            and abs(values["w"] - box.w) < 0.01
            and abs(values["h"] - box.h) < 0.01
        ):
            fill = values["fill"]
    if fill is None:
        parent = canvas.nodes[name].parent or "canvas"
        return canvas_background(canvas, parent, theme)
    return theme[fill]


def text_rule_problems(canvas: Canvas) -> list[str]:
    problems = []
    # Join wrapped lines of one container so a wrapped phrase still matches.
    groups: dict[str, list[str]] = {}
    for item in canvas.texts:
        groups.setdefault(item.container or "canvas", []).append(item.content)
    content = [" ".join(lines) for lines in groups.values()]
    joined = "\n".join(content + [canvas.title, canvas.desc])
    for text in REQUIRED_TEXT.get(canvas.name, ()):
        if text not in joined:
            problems.append(f"{canvas.name}: required text {text!r} is absent")
    for text in FORBIDDEN_TEXT.get(canvas.name, ()) + GLOBAL_FORBIDDEN:
        if re.search(rf"(?<![A-Za-z0-9]){re.escape(text)}(?![A-Za-z0-9])", joined):
            problems.append(
                f"{canvas.name}: retired or opaque text {text!r} is present"
            )
    drawn = "\n".join(content)
    for text in EXACTLY_ONCE.get(canvas.name, ()):
        count = len(re.findall(rf"(?<![A-Za-z-]){re.escape(text)}(?![A-Za-z-])", drawn))
        if count != 1:
            problems.append(
                f"{canvas.name}: {text!r} must appear exactly once; found {count}"
            )
    return problems


def owner_problems() -> list[str]:
    if set(DIAGRAM_OWNERS) != set(DIAGRAMS):
        return ["diagram owner inventory must equal the generated diagram inventory"]
    problems = []
    for name, owner in DIAGRAM_OWNERS.items():
        label = owner.relative_to(ROOT).as_posix()
        if not owner.is_file():
            problems.append(f"{name} diagram owner is missing: {label}")
            continue
        source = owner.read_text(encoding="utf-8")
        for theme in THEMES:
            filename = f"{name}-{theme['name']}.svg"
            if filename not in source:
                problems.append(f"{label} does not reference {filename}")
    return problems


def other_public_svg_problems() -> list[str]:
    problems = []
    registered = set(OTHER_PUBLIC_SVGS)
    for path in sorted([*(ROOT / "assets").glob("*.svg"), *PLOT_DIR.glob("*.svg")]):
        if path not in registered:
            problems.append(
                f"unregistered public SVG {path.relative_to(ROOT).as_posix()}"
            )
    for path in OTHER_PUBLIC_SVGS:
        label = path.relative_to(ROOT).as_posix()
        if not path.is_file() or path.is_symlink():
            problems.append(f"missing or linked public SVG {label}")
            continue
        problems.extend(
            accessibility_problems(label, path.read_text(encoding="utf-8"))
        )
    return problems


def build_all() -> tuple[dict[str, str], list[str]]:
    outputs: dict[str, str] = {}
    problems: list[str] = []
    for name, function in DIAGRAMS.items():
        canvas = function()
        if canvas.name != name:
            problems.append(f"diagram {name} returned canvas {canvas.name}")
        problems.extend(canvas.problems())
        problems.extend(contrast_problems(canvas))
        problems.extend(text_rule_problems(canvas))
        for theme in themes_for(name):
            filename = f"{name}-{theme['name']}.svg"
            svg = canvas.render(theme)
            problems.extend(accessibility_problems(f"docs/diagrams/{filename}", svg))
            outputs[filename] = svg
    return outputs, problems


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check", action="store_true", help="compare and validate the committed SVGs"
    )
    mode.add_argument(
        "--write-font-metrics", action="store_true", help="refresh the committed widths"
    )
    mode.add_argument(
        "--check-font-metrics", action="store_true", help="compare the committed widths"
    )
    args = parser.parse_args()

    if args.write_font_metrics or args.check_font_metrics:
        expected = _metrics_bytes(measured_font_metrics())
        if args.write_font_metrics:
            METRICS_PATH.write_bytes(expected)
            print(f"wrote {METRICS_PATH.relative_to(ROOT).as_posix()}")
            return
        if not METRICS_PATH.is_file() or METRICS_PATH.read_bytes() != expected:
            raise SystemExit(
                "committed font metrics differ from the installed font files"
            )
        print("OK: committed diagram font metrics match the installed font files")
        return

    outputs, problems = build_all()
    problems.extend(owner_problems())
    problems.extend(other_public_svg_problems())
    expected_files = set(outputs)
    actual_files = {path.name for path in OUT_DIR.glob("*.svg")}
    if args.check:
        for filename, svg in outputs.items():
            path = OUT_DIR / filename
            if not path.is_file():
                problems.append(f"missing docs/diagrams/{filename}")
            elif path.read_text(encoding="utf-8") != svg:
                problems.append(f"stale docs/diagrams/{filename}")
        for filename in sorted(actual_files - expected_files):
            problems.append(f"unregistered docs/diagrams/{filename}")
    if problems:
        for problem in problems:
            print(problem)
        if args.check:
            print("run: python3 scripts/gen_diagrams.py")
        raise SystemExit(1)
    if args.check:
        print(
            f"OK: {len(outputs)} diagram files are current; text fits, connectors "
            "attach, contrast is at least 4.5:1, and the accessibility contract holds"
        )
        return
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for filename in sorted(actual_files - expected_files):
        (OUT_DIR / filename).unlink()
        print(f"removed docs/diagrams/{filename}")
    for filename, svg in sorted(outputs.items()):
        (OUT_DIR / filename).write_text(svg, encoding="utf-8", newline="\n")
        print(f"wrote docs/diagrams/{filename} ({len(svg)} bytes)")


if __name__ == "__main__":
    main()
