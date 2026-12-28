from __future__ import annotations

import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import render_profile as renderer


def visible_words(markdown: str) -> list[str]:
    text = re.sub(r"<!--.*?-->", " ", markdown, flags=re.DOTALL)
    text = re.sub(
        r'<img\b[^>]*\balt="([^"]*)"[^>]*>',
        lambda match: " " + match.group(1) + " ",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"!?\[([^]]+)]\([^)]+\)", r"\1", text)
    return re.findall(r"[A-Za-z0-9][A-Za-z0-9’'./+-]*", text)


class ManifestTests(unittest.TestCase):
    def test_non_https_project_url_fails_loudly(self) -> None:
        source = renderer.MANIFEST.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "profile.toml"
            path.write_text(source.replace(
                "https://github.com/MoiricDev/FabricO11y",
                "http://github.com/MoiricDev/FabricO11y",
            ))
            with self.assertRaisesRegex(ValueError, "absolute HTTPS URL"):
                renderer.load_profile(path)

    def test_unknown_manifest_fields_fail_loudly(self) -> None:
        source = renderer.MANIFEST.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "profile.toml"
            path.write_text(
                source.replace("schema_version = 5", "schema_version = 5\nextra = true")
            )
            with self.assertRaisesRegex(ValueError, "unknown extra"):
                renderer.load_profile(path)

    def test_removed_personal_link_fields_fail_loudly(self) -> None:
        source = renderer.MANIFEST.read_text(encoding="utf-8")
        for extra_line in (
            'email_address = "person@example.com"',
            'resume_path = "./assets/resume.pdf"',
        ):
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "profile.toml"
                path.write_text(f"{source}\n{extra_line}\n", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "unknown"):
                    renderer.load_profile(path, Path(directory))

    def test_committed_resume_assets_fail_loudly(self) -> None:
        source = renderer.MANIFEST.read_text(encoding="utf-8")
        for filename in ("sample.pdf", "sample.docx"):
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                manifest = root / "profile.toml"
                manifest.write_text(source, encoding="utf-8")
                assets_dir = root / "assets"
                assets_dir.mkdir()
                (assets_dir / filename).write_bytes(b"%PDF-1.4\n")
                with self.assertRaisesRegex(ValueError, "resume documents"):
                    renderer.load_profile(manifest, root)


class RenderingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.profile = renderer.load_profile()
        self.readme = renderer.README.read_text(encoding="utf-8")

    def test_generated_output_is_idempotent(self) -> None:
        once = renderer.render_all(self.profile, self.readme)
        twice = renderer.render_all(self.profile, once[renderer.README])
        self.assertEqual(once, twice)

    def test_only_marked_regions_are_replaced(self) -> None:
        source = (
            "Human prose.\n"
            "<!-- profile:begin:projects -->old<!-- profile:end:projects -->\n"
        )
        updated, seen = renderer.apply_blocks(source, {"projects": "new"})
        self.assertIn("Human prose.", updated)
        self.assertIn("new", updated)
        self.assertNotIn("old", updated)
        self.assertEqual(seen, {"projects"})

    def test_missing_duplicate_and_unknown_markers_fail(self) -> None:
        with self.assertRaisesRegex(ValueError, "missing marker"):
            renderer.apply_blocks("plain", {"projects": "new"})
        duplicate = (
            "<!-- profile:begin:projects --><!-- profile:end:projects -->"
            "<!-- profile:begin:projects --><!-- profile:end:projects -->"
        )
        with self.assertRaisesRegex(ValueError, "duplicate marker"):
            renderer.apply_blocks(duplicate, {"projects": "new"})
        unknown = "<!-- profile:begin:other --><!-- profile:end:other -->"
        with self.assertRaisesRegex(ValueError, "unknown marker"):
            renderer.apply_blocks(unknown, {"projects": "new"})

    def test_svg_assets_are_self_contained_and_accessible(self) -> None:
        namespace = "{http://www.w3.org/2000/svg}"
        for path, svg in renderer.render_assets(self.profile).items():
            with self.subTest(asset=path.name):
                renderer.validate_svg(svg)
                root = ET.fromstring(svg)
                self.assertIn("viewBox", root.attrib)
                if root.attrib.get("aria-hidden") != "true":
                    self.assertIsNotNone(root.find(f"{namespace}title"))
                if path.name.startswith("profile-banner"):
                    self.assertIsNotNone(root.find(f"{namespace}desc"))
                    self.assertIn("prefers-reduced-motion: reduce", svg)
                else:
                    self.assertNotIn("animation", svg)
                self.assertNotIn("href", svg.lower())

    def test_first_frame_of_the_hero_is_the_finished_drawing(self) -> None:
        for theme in renderer.THEMES:
            svg = renderer.render_hero(self.profile, theme)
            self.assertIn("animation-delay", svg)
            self.assertNotIn("animation-delay: -", svg)
            self.assertNotIn("fill-mode", svg)
            for start in re.findall(r"[{,\s]0%[^{]*\{([^}]*)\}", svg):
                self.assertRegex(start, r"translateY\(0\)|scaleY\(1\)")

    def test_linkedin_banner_has_no_words_and_the_right_size(self) -> None:
        svg = renderer.render_linkedin_banner()
        self.assertNotIn("<text", svg)
        self.assertNotIn("animation", svg)
        size = (renderer.LINKEDIN_WIDTH, renderer.LINKEDIN_HEIGHT)
        self.assertEqual(size, (1584, 396))
        png = (renderer.ASSETS / "linkedin" / "linkedin-banner.png").read_bytes()
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
        width, height = (int.from_bytes(png[at : at + 4], "big") for at in (16, 20))
        self.assertEqual((width, height), size)

    def test_every_asset_has_a_dark_and_a_light_version(self) -> None:
        names = {
            path.name
            for path in renderer.render_assets(self.profile)
            if path.parent == renderer.ASSETS
        }
        dark = {n.removesuffix("-dark.svg") for n in names if n.endswith("-dark.svg")}
        light = {
            n.removesuffix("-light.svg") for n in names if n.endswith("-light.svg")
        }
        self.assertEqual(dark, light)
        self.assertEqual(len(names), len(dark) + len(light))


class ReadmeContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.readme = renderer.README.read_text(encoding="utf-8")

    def test_generated_files_are_current(self) -> None:
        profile = renderer.load_profile()
        wanted = renderer.render_all(profile, self.readme)
        for path, content in wanted.items():
            self.assertTrue(path.is_file(), path)
            self.assertEqual(path.read_text(encoding="utf-8"), content, path)

    def test_human_readable_word_count_is_compact(self) -> None:
        count = len(visible_words(self.readme))
        self.assertGreaterEqual(count, 150)
        self.assertLessEqual(count, 250)

    def test_selected_work_has_direct_project_links(self) -> None:
        headings = re.findall(r"^## (.+)$", self.readme, flags=re.MULTILINE)
        self.assertEqual(headings, ["What I build in my own time"])
        for repository in (
            "MoiricDev/FabricO11y",
            "MoiricDev/Nomos",
            "MoiricDev/HexCore/tree/develop",
            "MoiricDev/Milieu",
            "kmosoti/splunk-dashboard-studio-python",
        ):
            url = f"https://github.com/{repository}"
            self.assertEqual(self.readme.count(f"]({url})"), 1)

    def test_moiricdev_organization_is_linked(self) -> None:
        self.assertIn("](https://github.com/MoiricDev)", self.readme)

    def test_every_referenced_asset_exists(self) -> None:
        for name in re.findall(r"\./assets/([\w.-]+)", self.readme):
            self.assertTrue((renderer.ASSETS / name).is_file(), name)

    def test_retired_profile_material_does_not_return(self) -> None:
        lowered = self.readme.lower()
        for forbidden in (
            "3,000",
            "3000",
            "splunk roles",
            "skill badge",
            "trophy",
            "blackcell",
            "kernform",
            "viabilitygrid",
            "cognitive-miniworld",
            "gordian",
            "learning-os",
            "metron",
            "ui-servo",
            "project-field",
        ):
            self.assertNotIn(forbidden, lowered)

    def test_no_personal_contact_or_resume_assets_exposed(self) -> None:
        manifest_text = renderer.MANIFEST.read_text(encoding="utf-8")
        email_pattern = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
        self.assertNotIn("mailto:", self.readme.lower())
        self.assertIsNone(email_pattern.search(self.readme))
        self.assertIsNone(email_pattern.search(manifest_text))
        assets_dir = renderer.ROOT / "assets"
        forbidden_assets = [
            path
            for path in assets_dir.rglob("*")
            if path.is_file() and path.suffix.casefold() in {".pdf", ".docx"}
        ]
        self.assertEqual(forbidden_assets, [])


if __name__ == "__main__":
    unittest.main()
