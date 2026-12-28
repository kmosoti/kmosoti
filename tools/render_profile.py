#!/usr/bin/env python3
"""Render deterministic GitHub profile blocks and SVGs from profile.toml.

The palette and the drawings come from the website, kennedy.mosoti.dev
(source: github.com/kmosoti/kennedy-mosoti-dev, `tokens.css` and `art.rs`).
"""

from __future__ import annotations

import argparse
import html
import math
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import tomllib

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "profile.toml"
README = ROOT / "README.md"
ASSETS = ROOT / "assets"

# The website's color tokens, converted from OKLCH to sRGB.
THEMES = {
    "dark": {
        "canvas": "#090b0f",
        "surface": "#13161c",
        "raised": "#1e2229",
        "border": "#2b2f37",
        "ink": "#e0deda",
        "muted": "#6b6f77",
        "fill": "#393d45",
        "ok": "#87c0a1",
        "duck": "#d7c388",
        "glass": "0.06",
    },
    "light": {
        "canvas": "#f8f5ee",
        "surface": "#fdfcf8",
        "raised": "#efebe2",
        "border": "#d8d4cc",
        "ink": "#191610",
        "muted": "#838078",
        "fill": "#d8d4cc",
        "ok": "#3f765a",
        "duck": "#eeda9e",
        "glass": "0.7",
    },
}
ACCENT = "#f9cc1a"
ON_ACCENT = "#19160b"
ACCENT_EDGE = "#a17904"

SANS = "'Schibsted Grotesk', -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', Helvetica, Arial, sans-serif"

BUTTON_STYLES = {"primary", "quiet"}
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
MARKER = re.compile(
    r"(?P<open><!--\s*profile:begin:(?P<name>[\w-]+)\s*-->)"
    r".*?"
    r"(?P<close><!--\s*profile:end:(?P=name)\s*-->)",
    re.DOTALL,
)

# Surface marks for the small planet beside each project.
ICONS = {
    "marks": '<path d="M-9 -6h7M2 4h8"/>',
    "face": '<path d="M-6 -4v2M6 -4v2M-6 4q6 6 12 0"/>',
    "moons": '<circle cx="-5" cy="-4" r="3"/><circle cx="5" cy="5" r="4"/>',
    "bands": '<path d="M-14 -5h28M-15 3h30"/>',
}

# Small drawings for the buttons, about 20 units across, from the same world as
# the hero. "{ink}" marks solid parts.
BUTTON_ICONS = {
    "envelope": '<path d="M-9 -6.5h18v13h-18ZM-9 -6.5l9 7.5l9 -7.5"/>',
    "planet": '<circle r="6.5"/><path d="M-6.4 -1C-14 2 -13 5.5 -3 3.6C7 1.8 14 -3 12.4 -5C11 -6.2 8.5 -5.2 5.6 -3.4"/>',
    "helmet": '<circle r="9"/><rect x="-4.5" y="-3.5" width="10.5" height="7" rx="2.5"/>',
    "server": '<rect x="-8" y="-9.5" width="16" height="19" rx="3"/><path d="M-3 1q3 3.5 6 0"/>'
    '<g fill="{ink}" stroke="none"><circle cx="-3" cy="-3.5" r="1.4"/><circle cx="3" cy="-3.5" r="1.4"/></g>',
}


@dataclass(frozen=True)
class Button:
    label: str
    icon: str
    url: str
    style: str

    @property
    def slug(self) -> str:
        return re.sub(r"[^a-z0-9]+", "-", self.label.casefold()).strip("-")


@dataclass(frozen=True)
class Project:
    name: str
    url: str
    kind: str
    language: str
    icon: str
    summary: str


@dataclass(frozen=True)
class Mention:
    """A smaller project, listed in one line below the selected ones."""

    name: str
    url: str
    summary: str


@dataclass(frozen=True)
class Profile:
    identity: dict[str, str]
    buttons: tuple[Button, ...]
    projects: tuple[Project, ...]
    also: tuple[Mention, ...]


def _exact_keys(name: str, value: dict[str, object], expected: set[str]) -> None:
    actual = set(value)
    if actual != expected:
        missing = sorted(expected - actual)
        unknown = sorted(actual - expected)
        details = []
        if missing:
            details.append("missing " + ", ".join(missing))
        if unknown:
            details.append("unknown " + ", ".join(unknown))
        raise ValueError(f"{name}: {'; '.join(details)}")


def _string_table(name: str, value: object, expected: set[str]) -> dict[str, str]:
    if not isinstance(value, dict):
        raise TypeError(f"{name} must be a table")
    _exact_keys(name, value, expected)
    result: dict[str, str] = {}
    for key, item in value.items():
        if not isinstance(item, str) or not item.strip():
            raise ValueError(f"{name}.{key} must be a non-empty string")
        if "mailto:" in item.casefold() or EMAIL.search(item):
            raise ValueError(
                f"{name}.{key} must not expose email addresses in the public profile"
            )
        result[key] = item.strip()
    return result


def _rows(name: str, value: object, expected: set[str]) -> list[dict[str, str]]:
    if not isinstance(value, list):
        raise TypeError(f"{name} must be an array of tables")
    if not value:
        raise ValueError(f"{name} must contain at least one entry")
    rows = [
        _string_table(f"{name}[{index}]", row, expected)
        for index, row in enumerate(value)
    ]
    for index, row in enumerate(rows):
        _https_url(f"{name}[{index}].url", row["url"])
    if len({row["url"].casefold().rstrip("/") for row in rows}) != len(rows):
        raise ValueError(f"{name} URLs must be unique")
    return rows


def _https_url(name: str, value: str) -> None:
    parsed = urlparse(value)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError(f"{name} must be an absolute HTTPS URL")


def _reject_resume_assets(root: Path) -> None:
    assets_dir = root / "assets"
    if not assets_dir.is_dir():
        return
    forbidden = sorted(
        str(candidate.relative_to(root))
        for candidate in assets_dir.rglob("*")
        if candidate.is_file() and candidate.suffix.casefold() in {".pdf", ".docx"}
    )
    if forbidden:
        raise ValueError(
            "public profile assets must not include resume documents: "
            + ", ".join(forbidden)
        )


def load_profile(path: Path = MANIFEST, root: Path = ROOT) -> Profile:
    with path.open("rb") as stream:
        raw = tomllib.load(stream)

    _exact_keys(
        "profile.toml",
        raw,
        {"schema_version", "identity", "buttons", "projects", "also"},
    )
    if raw["schema_version"] != 5:
        raise ValueError("schema_version must be 5")

    identity = _string_table("identity", raw["identity"], {"name", "role", "scene"})
    buttons = tuple(
        Button(**row)
        for row in _rows("buttons", raw["buttons"], {"label", "icon", "url", "style"})
    )
    for button in buttons:
        if button.style not in BUTTON_STYLES:
            raise ValueError(f"unknown button style: {button.style}")
        if button.icon not in BUTTON_ICONS:
            raise ValueError(f"unknown button icon: {button.icon}")
    if len({button.slug for button in buttons}) != len(buttons):
        raise ValueError("button labels must be unique")

    projects = tuple(
        Project(**row)
        for row in _rows(
            "projects",
            raw["projects"],
            {"name", "url", "kind", "language", "icon", "summary"},
        )
    )
    for project in projects:
        if project.icon not in ICONS:
            raise ValueError(f"unknown project icon: {project.icon}")

    also = tuple(
        Mention(**row) for row in _rows("also", raw["also"], {"name", "url", "summary"})
    )

    _reject_resume_assets(root)
    return Profile(identity, buttons, projects, also)


def _xml(value: str) -> str:
    return html.escape(value, quote=True)


def _md(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ")


# --- Drawings, after the website's art.rs ---------------------------------

WIDTH, HEIGHT = 1000, 440

# Slow, small movements. Each one starts and ends at the still drawing, and none
# starts part-way through. An app that shows the first frame alone, or no motion
# at all, shows the finished picture.
MOTION = """
    .bob { animation: bob 7s ease-in-out infinite; }
    .drift { animation: drift 18s ease-in-out infinite; }
    .star { animation: twinkle 5s ease-in-out infinite; }
    .lamp { animation: twinkle 3s ease-in-out infinite; }
    .eyes { animation: blink 6s linear infinite; transform-box: fill-box; transform-origin: center; }
    .pour { animation: pour 4s ease-in-out infinite; transform-origin: 14px -54px; }
    .drops { animation: fall 1s linear infinite; }
    .hop { animation: hop 4s ease-in-out infinite; }
    @keyframes bob { 50% { transform: translateY(-9px) rotate(6deg); } }
    @keyframes drift { 50% { transform: translateX(24px) rotate(-5deg); } }
    @keyframes twinkle { 50% { opacity: .25; } }
    @keyframes blink { 0%, 95%, 100% { transform: scaleY(1); } 97.5% { transform: scaleY(.1); } }
    @keyframes pour { 50% { transform: rotate(5deg); } }
    @keyframes fall { 50% { transform: translateY(8px); opacity: 0; } 51% { transform: translateY(-6px); opacity: 0; } }
    @keyframes hop { 0%, 60%, 100% { transform: translateY(0); } 70%, 90% { transform: translateY(-6px); } 80% { transform: translateY(0); } }
    @media (prefers-reduced-motion: reduce) { * { animation: none !important; } }
"""


def _delay(seed: int, period: float) -> str:
    """A fixed wait, so that things of one kind don't move in step."""
    return f'style="animation-delay: {seed * 7 % 10 * period / 10:g}s"'

EDGE, RISE = 424.0, 250.0


def _ground(x: float) -> tuple[float, float]:
    """Height and tilt of the planet's surface at x."""
    t = x / WIDTH
    slope = -RISE * (1 - 2 * t) / WIDTH
    return EDGE - RISE * t * (1 - t), math.degrees(math.atan(slope))


def _on_ground(x: float, scale: float, drawing: str) -> str:
    y, tilt = _ground(x)
    return (
        f'<g transform="translate({x:g} {y + 3:.1f}) rotate({tilt:.1f}) '
        f'scale({scale:g})">{drawing}</g>'
    )


def _server(c: dict[str, str], w: int, h: int, seed: int) -> str:
    left = -w / 2
    out = [
        f'<rect x="{left:g}" y="{-h}" width="{w}" height="{h}" rx="5" fill="{c["surface"]}"/>'
    ]
    for slot in range(max(0, (h - 34) // 11)):
        y = -h + 36 + slot * 11
        out.append(f'<path d="M{left + 8:g} {y}H{w / 2 - 18:g}"/>')
        out.append(
            f'<circle cx="{w / 2 - 9:g}" cy="{y}" r="2.6" fill="{c["ok"]}" stroke="none" class="lamp" {_delay(seed + slot * 3, 3)}/>'
        )
    eye = -h + 13
    out.append(
        f'<g class="eyes" {_delay(seed, 6)} fill="{c["ink"]}" stroke="none"><circle cx="-7" cy="{eye}" r="2"/>'
        f'<circle cx="7" cy="{eye}" r="2"/></g><path d="M-5 {eye + 5}q5 6 10 0"/>'
    )
    return "".join(out)


def _gardener(c: dict[str, str]) -> str:
    return (
        f'<g fill="{c["surface"]}"><path d="M-15 -4v-22h11v22ZM4 -4v-22h11v22Z"/>'
        '<path d="M-20 -68h40a5 5 0 0 1 5 5v32a7 7 0 0 1 -7 7h-36a7 7 0 0 1 -7 -7v-32a5 5 0 0 1 5 -5Z"/>'
        '<circle cy="-86" r="24"/></g>'
        f'<path fill="{c["fill"]}" d="M-12 -94h26a6 6 0 0 1 6 6v6a6 6 0 0 1 -6 6h-26Z"/>'
        '<path d="M8 -89h6"/><g class="pour">'
        f'<path fill="{c["surface"]}" d="M14 -60l28 12l-4 10l-28 -10Z"/>'
        f'<path fill="{c["fill"]}" d="M38 -56h22v22h-22Z"/>'
        '<path d="M60 -40l16 -14M42 -56a8 8 0 0 1 14 0"/></g>'
        '<path class="drops" d="M80 -50l3 8M88 -48l3 9M78 -36l3 8M88 -32l2 8"/>'
    )


def _duck(c: dict[str, str]) -> str:
    return (
        f'<circle r="56" fill="#ffffff" fill-opacity="{c["glass"]}"/>'
        f'<path fill="{c["duck"]}" d="M-36 14C-36 2 -30 -2 -20 0C-10 2 -4 0 -4 -6A21 21 0 1 1 30 -4C36 4 34 34 6 36C-20 38 -36 32 -36 14Z"/>'
        f'<path fill="{c["fill"]}" d="M32 -22C42 -24 46 -18 44 -14C40 -10 34 -10 31 -11Z"/>'
        f'<circle cx="19" cy="-22" r="3.2" fill="{c["ink"]}" stroke="none"/>'
        '<path d="M-18 14c8 10 22 8 26 -4M-40 -18a44 44 0 0 1 20 -22"/>'
    )


def _ringed_planet(c: dict[str, str]) -> str:
    return (
        f'<circle r="40" fill="{c["fill"]}"/>'
        '<path d="M-39 -10C-88 8 -84 30 -20 20C44 10 92 -18 78 -30C70 -36 54 -32 37 -20"/>'
        '<path d="M-14 -20h10M8 8h12M-20 4h6"/>'
    )


def render_hero(profile: Profile, theme: str) -> str:
    identity, c = profile.identity, THEMES[theme]
    stars = "".join(
        f'<path class="star" {_delay(index, 5)} d="M{x} {y - 6}v12M{x - 6} {y}h12"/>'
        for index, (x, y) in enumerate(
            ((60, 262), (300, 232), (560, 214), (735, 60), (955, 226))
        )
    )
    servers = "".join(
        # The gardener waters the smallest one, and it hops.
        _on_ground(
            x,
            1,
            f'<g class="hop">{_server(c, w, h, index)}</g>'
            if h == 42
            else _server(c, w, h, index),
        )
        for index, (x, w, h) in enumerate((
            (52, 54, 66),
            (138, 46, 98),
            (232, 62, 78),
            (322, 46, 110),
            (404, 54, 62),
            (606, 42, 42),
            (680, 50, 110),
            (766, 60, 70),
            (856, 48, 98),
            (944, 58, 66),
        ))
    )
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" role="img" aria-labelledby="title description">
  <title id="title">{_xml(identity["name"])}, {_xml(identity["role"])}</title>
  <desc id="description">{_xml(identity["scene"])}</desc>
  <style>{MOTION}  </style>
  <defs><clipPath id="card"><rect width="{WIDTH}" height="{HEIGHT}" rx="16"/></clipPath></defs>
  <g clip-path="url(#card)">
    <rect width="{WIDTH}" height="{HEIGHT}" fill="{c["canvas"]}"/>
    <g fill="none" stroke="{c["ink"]}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
      <g stroke="{c["muted"]}">{stars}</g>
      <g transform="translate(640 226) scale(.62)" stroke-width="3"><g class="drift">{_ringed_planet(c)}</g></g>
      <g transform="translate(886 112) scale(1.1) rotate(-12)"><g class="bob">{_duck(c)}</g></g>
      <path fill="{c["canvas"]}" d="M-10 460V{EDGE:g}H0Q500 {EDGE - RISE / 2:g} 1000 {EDGE:g}H1010V460Z"/>
      <path stroke="{c["muted"]}" d="M300 396l14 6l14 -8M520 384h22M700 404l18 5"/>
      {servers}
      {_on_ground(492, 1, _gardener(c))}
    </g>
    <g fill="{c["ink"]}" font-family="{SANS}">
      <text x="48" y="112" font-size="80" font-weight="700" letter-spacing="-1.6">{_xml(identity["name"])}</text>
      <text x="52" y="164" font-size="31" font-weight="600">{_xml(identity["role"])}</text>
    </g>
  </g>
  <rect x=".5" y=".5" width="{WIDTH - 1}" height="{HEIGHT - 1}" rx="15.5" fill="none" stroke="{c["border"]}"/>
</svg>
'''


# LinkedIn's banner size. The profile photo covers the lower left, so nothing
# but sky goes there.
LINKEDIN_WIDTH, LINKEDIN_HEIGHT = 1584, 396


def render_linkedin_banner() -> str:
    """The same planet, seen from further along, with no words on it.

    LinkedIn already shows the name, the headline, and the photo.
    """
    c = THEMES["dark"]
    crest_x, crest_y, bend = 1060, 322, 0.00018

    def place(x: float, drawing: str) -> str:
        y = crest_y + bend * (x - crest_x) ** 2 + 4
        tilt = math.degrees(math.atan(2 * bend * (x - crest_x)))
        return (
            f'<g transform="translate({x:g} {y:.1f}) rotate({tilt:.1f}) scale(1.6)">'
            f"{drawing}</g>"
        )

    servers = "".join(
        place(x, _server(c, w, h, 0))
        for x, w, h in (
            (640, 54, 66),
            (745, 46, 98),
            (860, 62, 78),
            (1172, 42, 42),
            (1277, 50, 110),
            (1396, 60, 70),
            (1506, 46, 98),
        )
    )
    stars = "".join(
        f"M{x} {y - 8}v16M{x - 8} {y}h16"
        for x, y in (
            (96, 74),
            (180, 118),
            (270, 56),
            (600, 164),
            (770, 88),
            (930, 52),
            (1120, 112),
            (1236, 58),
            (1540, 84),
        )
    )
    edge = crest_y + bend * crest_x**2
    far = crest_y + bend * (LINKEDIN_WIDTH - crest_x) ** 2
    turn_y = crest_y - bend * crest_x * (LINKEDIN_WIDTH - crest_x)
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{LINKEDIN_WIDTH}" height="{LINKEDIN_HEIGHT}" viewBox="0 0 {LINKEDIN_WIDTH} {LINKEDIN_HEIGHT}" role="img" aria-labelledby="title">
  <title id="title">An astronaut waters a small planet of smiling servers while a rubber duck in a helmet floats past</title>
  <rect width="{LINKEDIN_WIDTH}" height="{LINKEDIN_HEIGHT}" fill="{c["canvas"]}"/>
  <g fill="none" stroke="{c["ink"]}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
    <path stroke="{c["muted"]}" stroke-width="3" d="{stars}"/>
    <g transform="translate(430 84) scale(1.15)" stroke-width="2.4">{_ringed_planet(c)}</g>
    <g transform="translate(1396 104) scale(1.35) rotate(-12)" stroke-width="2.3">{_duck(c)}</g>
    <path stroke-width="3.2" fill="{c["canvas"]}" d="M0 {edge:.1f}Q{LINKEDIN_WIDTH / 2:g} {turn_y:.1f} {LINKEDIN_WIDTH} {far:.1f}V500H0Z"/>
    <path stroke="{c["muted"]}" stroke-width="3" d="M800 372l20 8l20 -12M1010 356h32M1240 366l28 8"/>
    {servers}
    {place(985, _gardener(c))}
  </g>
</svg>
'''
    # A still picture needs none of the hero's motion hooks.
    return re.sub(r' (?:class="[a-z]+"|style="animation-delay: [\d.]+s")', "", svg)


def render_button(button: Button, theme: str) -> str:
    """A key you can press: an outlined face on a thicker lower edge.

    Two fit side by side on a 360-pixel phone.
    """
    c = THEMES[theme]
    if button.style == "primary":
        face, ink = ACCENT, ON_ACCENT
        line = ON_ACCENT if theme == "light" else ACCENT
        edge = ON_ACCENT if theme == "light" else ACCENT_EDGE
    else:
        face, ink = c["surface"], c["ink"]
        line = c["ink"]
        edge = c["ink"] if theme == "light" else c["muted"]
    drawing = BUTTON_ICONS[button.icon].replace("{ink}", ink)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="136" height="48" viewBox="0 0 136 48" role="img" aria-labelledby="title">
  <title id="title">{_xml(button.label)}</title>
  <rect x="1" y="6" width="134" height="41" rx="8" fill="{edge}" stroke="{edge}" stroke-width="2"/>
  <rect x="1" y="1" width="134" height="41" rx="8" fill="{face}" stroke="{line}" stroke-width="2"/>
  <g transform="translate(20 21.5)" fill="none" stroke="{ink}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{drawing}</g>
  <text x="37" y="27" fill="{ink}" font-family="{SANS}" font-size="15" font-weight="600">{_xml(button.label)}</text>
</svg>
'''


def render_icon(icon: str, theme: str) -> str:
    c = THEMES[theme]
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="40" height="40" viewBox="-20 -20 40 40" aria-hidden="true">
  <g fill="none" stroke="{c["ink"]}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle r="16" fill="{c["fill"]}"/>{ICONS[icon]}</g>
</svg>
'''


# --- README blocks ---------------------------------------------------------


def _picture(stem: str, alt: str, size: str) -> str:
    return (
        f'<picture><source media="(prefers-color-scheme: dark)" srcset="./assets/{stem}-dark.svg">'
        f'<img src="./assets/{stem}-light.svg" alt="{_xml(alt)}" {size}></picture>'
    )


def render_blocks(profile: Profile) -> dict[str, str]:
    identity = profile.identity
    hero = _picture(
        "profile-banner",
        f"{identity['name']}, {identity['role']}. {identity['scene']}",
        'width="100%"',
    )
    buttons = [
        f'<a href="{_xml(button.url)}">'
        + _picture(f"key-{button.slug}", button.label, 'width="136"')
        + "</a>"
        for button in profile.buttons
    ]
    # The planet shares a cell with the name. In a cell of its own, it shrinks
    # to a dot on a phone.
    projects = ["| Project | What it does |", "| :-- | :-- |"]
    projects += [
        f"| {_picture(f'planet-{project.icon}', '', 'width="28" align="absmiddle"')} "
        f"**[{_md(project.name)}]({project.url})**<br>{_md(project.kind)}, {_md(project.language)} "
        f"| {_md(project.summary)} |"
        for project in profile.projects
    ]
    return {
        "hero": hero,
        "buttons": "<p>\n" + "\n".join(buttons) + "\n</p>",
        "projects": "\n".join(["", *projects, ""]),
        "also": "\n".join(
            f"Also: [{_md(item.name)}]({item.url}), {_md(item.summary)}"
            for item in profile.also
        ),
    }


def apply_blocks(readme: str, blocks: dict[str, str]) -> tuple[str, set[str]]:
    seen: set[str] = set()

    def replace(match: re.Match[str]) -> str:
        name = match["name"]
        if name in seen:
            raise ValueError(f"duplicate marker pair: {name}")
        seen.add(name)
        if name not in blocks:
            raise ValueError(f"unknown marker pair: {name}")
        return f"{match['open']}\n{blocks[name]}\n{match['close']}"

    updated = MARKER.sub(replace, readme)
    missing = set(blocks) - seen
    if missing:
        raise ValueError(
            "README is missing marker pairs for: " + ", ".join(sorted(missing))
        )
    return updated, seen


def render_assets(profile: Profile) -> dict[Path, str]:
    assets: dict[Path, str] = {
        ASSETS / "linkedin" / "linkedin-banner.svg": render_linkedin_banner()
    }
    for theme in THEMES:
        assets[ASSETS / f"profile-banner-{theme}.svg"] = render_hero(profile, theme)
        for button in profile.buttons:
            path = ASSETS / f"key-{button.slug}-{theme}.svg"
            assets[path] = render_button(button, theme)
        for project in profile.projects:
            path = ASSETS / f"planet-{project.icon}-{theme}.svg"
            assets[path] = render_icon(project.icon, theme)
    return assets


def render_all(profile: Profile, readme: str) -> dict[Path, str]:
    updated, _ = apply_blocks(readme, render_blocks(profile))
    return {README: updated, **render_assets(profile)}


def validate_svg(svg: str) -> None:
    root = ET.fromstring(svg)
    if root.tag != "{http://www.w3.org/2000/svg}svg":
        raise ValueError("generated asset is not an SVG")
    if "viewBox" not in root.attrib:
        raise ValueError("generated SVG has no viewBox")
    lowered = svg.lower()
    forbidden = ("<script", "<animate", "javascript:", "<foreignobject", "<image")
    if any(token in lowered for token in forbidden):
        raise ValueError("generated SVG contains unsafe content or SMIL animation")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="fail if committed output has drifted"
    )
    args = parser.parse_args(argv)

    try:
        profile = load_profile()
        outputs = render_all(profile, README.read_text(encoding="utf-8"))
        for path, content in outputs.items():
            if path.suffix == ".svg":
                validate_svg(content)
    except (
        OSError,
        TypeError,
        ValueError,
        tomllib.TOMLDecodeError,
        ET.ParseError,
    ) as error:
        print(f"profile render failed: {error}", file=sys.stderr)
        return 2

    orphans = sorted(set(ASSETS.glob("*.svg")) - set(outputs))
    if args.check:
        stale = [
            str(path.relative_to(ROOT))
            for path, wanted in outputs.items()
            if not path.is_file() or path.read_text(encoding="utf-8") != wanted
        ]
        stale += [f"{path.relative_to(ROOT)} (unused)" for path in orphans]
        if stale:
            print(
                "stale generated profile output: " + ", ".join(stale), file=sys.stderr
            )
            return 1
        print("profile README and SVG assets are current")
        return 0

    for path, content in outputs.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT)}")
    for path in orphans:
        print(f"unused asset, delete it: {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
