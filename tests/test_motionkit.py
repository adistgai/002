"""Smoke tests for the Logo Motion Kit engine and CLI."""

import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from motionkit import MotionParams, animated_svg, audit_report, frame_svg, frame_state, load_catalog, load_spec
from motionkit.cli import main
from motionkit.render import export_gif, export_video, iter_frame_images

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples" / "sample-logo.svg"


class TestEngine(unittest.TestCase):
    def test_inspect_layers_and_bbox(self):
        spec = load_spec(SAMPLE)
        report = audit_report(spec)
        self.assertEqual(report["viewBox"], [0.0, 0.0, 512.0, 512.0])
        self.assertEqual(report["stats"]["layers"], 8)
        self.assertEqual(report["stats"]["stroked_layers"], 3)
        self.assertAlmostEqual(spec.layers[0].center[0], 256.0, delta=2)
        self.assertAlmostEqual(spec.layers[0].center[1], 256.0, delta=2)

    def test_animated_svg_is_valid_xml(self):
        """Wynik musi być poprawnym XML-em: Illustrator/Figma/resvg odrzucają zdublowany xmlns."""
        from lxml import etree

        spec = load_spec(SAMPLE)
        out = animated_svg(spec, MotionParams.from_options("pop-in", background=None))
        self.assertEqual(out.count('xmlns="http://www.w3.org/2000/svg"'), 1)
        root = etree.fromstring(out.encode())
        self.assertEqual(root.get("viewBox") is not None, True)

    def test_unsafe_content_stripped(self):
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" onload="alert(1)">'
            '<script>alert(1)</script><rect width="80" height="80" fill="red"/>'
            '<image href="https://evil.example/x.png" width="10" height="10"/></svg>'
        )
        spec = load_spec(svg)
        out = animated_svg(spec, MotionParams.from_options("pop-in"))
        self.assertNotIn("<script", out)
        self.assertNotIn("onload", out)
        self.assertNotIn("evil.example", out)
        self.assertIn("mk-layer-0", out)

    def test_all_presets_generate_css_and_frames(self):
        spec = load_spec(SAMPLE, measure=False)
        for name in load_catalog()["presets"]:
            params = MotionParams.from_options(name, duration=1.0, fps=10, width=64, height=64)
            css = animated_svg(spec, params)
            self.assertIn("@keyframes", css, name)
            self.assertIn("data-motion-preset", css, name)
            frame = frame_svg(spec, params, 0.5)
            self.assertIn("mk-layer-0", frame, name)
            img = next(iter_frame_images(spec, params))
            self.assertEqual(img.size, (64, 64))

    def test_advanced_effects(self):
        """Nowe efekty: rozmycie (focus-in), clip per warstwa (shutter-reveal), orbita wokół logo."""
        spec = load_spec(SAMPLE)

        focus = MotionParams.from_options("focus-in", background=None)
        svg = animated_svg(spec, focus)
        self.assertIn("feGaussianBlur", svg)
        self.assertIn("filter: blur(", svg)

        shutter = MotionParams.from_options("shutter-reveal", background=None)
        self.assertEqual(shutter.clip_mode, "global")
        svg = animated_svg(spec, shutter)
        self.assertIn("mk-wipe-clip", svg)

        # maska per warstwa jest nadal dostępna (clip_mode="per-layer")
        per_layer = MotionParams.from_options("wipe-reveal", clip_mode="per-layer", background=None)
        svg = animated_svg(spec, per_layer)
        self.assertIn("mk-clip-0", svg)
        self.assertIn("clip-path", svg)
        self.assertGreaterEqual(svg.count("mk-clip-rect-"), 8)

        orbit = MotionParams.from_options("orbit-build", background=None)
        self.assertEqual(orbit.origin, "logo")
        self.assertIn("transform-box: view-box", animated_svg(spec, orbit))

        # klatki są kompaktowane, ale animacja zostaje kompletna
        self.assertIn("@keyframes mk-kf-0", animated_svg(spec, focus))
        self.assertIn("100.00%", animated_svg(spec, focus))

    def test_loop_presets_are_seamless(self):
        for name, meta in load_catalog()["presets"].items():
            if not meta["loop"]:
                continue
            params = MotionParams.from_options(name)
            for i in range(3):
                a = frame_state(name, i, 3, 0.0, params).rounded()
                b = frame_state(name, i, 3, 1.0, params).rounded()
                self.assertEqual(a, b, f"{name} layer {i} loop seam")

    def test_exports(self):
        spec = load_spec(SAMPLE, measure=False)
        params = MotionParams.from_options("pop-in", duration=0.4, fps=10, width=64, height=64)
        with tempfile.TemporaryDirectory() as tmp:
            gif = Path(tmp) / "a.gif"
            export_gif(spec, params, gif)
            im = Image.open(gif)
            self.assertGreater(im.n_frames, 1)
            self.assertEqual(im.info.get("transparency"), 0)
            self.assertEqual(im.convert("RGBA").getpixel((0, 0))[3], 0)

            mp4 = Path(tmp) / "a.mp4"
            export_video(spec, params, mp4)
            self.assertIn(b"ftyp", mp4.read_bytes()[:32])

            webm = Path(tmp) / "a.webm"
            export_video(spec, params, webm)
            self.assertIn(b"\x1a\x45\xdf\xa3", webm.read_bytes()[:8])


class TestCLI(unittest.TestCase):
    def test_cli_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            self.assertEqual(main(["presets"]), 0)
            self.assertEqual(main(["inspect", str(SAMPLE), "--json", str(out / "audit.json")]), 0)
            data = json.loads((out / "audit.json").read_text())
            self.assertEqual(data["stats"]["layers"], 8)

            animated = out / "logo.svg"
            self.assertEqual(main(["animate", str(SAMPLE), "-p", "draw-on", "-o", str(animated)]), 0)
            self.assertIn("@keyframes", animated.read_text())

            optimized = out / "opt.svg"
            self.assertEqual(main(["optimize", str(SAMPLE), "-o", str(optimized)]), 0)
            self.assertTrue(optimized.exists())

            self.assertEqual(main([
                "batch", str(SAMPLE), "-o", str(out / "demo"),
                "--presets", "pop-in,float-loop", "--formats", "svg,gif",
                "--duration", "0.4", "--fps", "10", "--width", "64",
            ]), 0)
            self.assertTrue((out / "demo" / "gallery.html").exists())
            self.assertTrue((out / "demo" / "report.json").exists())


class TestTrace(unittest.TestCase):
    def _sample_png(self, path: Path) -> Path:
        im = Image.new("RGB", (240, 240), "#FFFFFF")
        draw = ImageDraw.Draw(im)
        draw.ellipse((40, 40, 200, 200), fill="#08080A")
        draw.ellipse((90, 90, 150, 150), fill="#FFFFFF")  # otwór w czarnym pierścieniu
        draw.rectangle((20, 210, 120, 228), fill="#E10025")
        im.save(path)
        return path

    def test_trace_creates_layered_transparent_svg(self):
        from motionkit.trace import trace_raster

        with tempfile.TemporaryDirectory() as tmp:
            png = self._sample_png(Path(tmp) / "logo.png")
            svg, meta = trace_raster(png, denoise=1)
            self.assertIn("<svg", svg)
            self.assertIn('id="color-black"', svg)
            self.assertIn('id="color-red"', svg)
            self.assertIn('fill-rule="evenodd"', svg)
            self.assertNotIn('fill="#FFFFFF"', svg)
            self.assertEqual(set(meta["layers"]), {"black", "red"})
            self.assertGreater(meta["total_paths"], 0)

            # wynik jest animowalny w motion-kicie (3 warstwy kolorów)
            spec = load_spec(svg)
            animated = animated_svg(spec, MotionParams.from_options("pop-in"))
            self.assertIn("@keyframes", animated)

    def test_cli_trace(self):
        with tempfile.TemporaryDirectory() as tmp:
            png = self._sample_png(Path(tmp) / "logo.png")
            out = Path(tmp) / "logo.svg"
            self.assertEqual(main([
                "trace", str(png), "-o", str(out),
                "--palette", "black=#08080A,red=#E10025",
                "--json", str(Path(tmp) / "trace.json"),
            ]), 0)
            self.assertIn("color-black", out.read_text())
            meta = json.loads((Path(tmp) / "trace.json").read_text())
            self.assertEqual(set(meta["layers"]), {"black", "red"})
            self.assertGreaterEqual(meta["total_paths"], 2)


if __name__ == "__main__":
    unittest.main()


class TestBetboardElements(unittest.TestCase):
    """Pliki elementów BETBOARD: każdy kawałek znaku i każda litera to osobna warstwa."""

    def test_elements_svg_has_named_layers(self):
        import json
        root = Path(__file__).resolve().parents[1]
        meta = json.loads((root / "assets/betboard/betboard-elements.json").read_text(encoding="utf-8"))
        names = [e["name"] for e in meta["elements"]]
        letters = [n for n in names if n.startswith("letter-")]
        self.assertEqual([n.split("-", 1)[1] for n in letters], list("BETBOARD"))
        spec = load_spec(root / "assets/betboard/betboard-elements.svg")
        self.assertEqual(len(spec.layers), len(names))
        self.assertEqual(spec.stats["texts"], 0)

    def test_slide_presets_move_from_their_side(self):
        for preset, axis, sign in [("slide-in-left", "dx", -1), ("slide-in-right", "dx", 1),
                                   ("slide-in-top", "dy", -1), ("slide-in-bottom", "dy", 1)]:
            params = MotionParams.from_options(preset, duration=1.8, background=None)
            start = frame_state(preset, 0, 5, 0.0, params)
            end = frame_state(preset, 0, 5, 1.0, params)
            self.assertGreater(sign * getattr(start, axis), 0, preset)
            self.assertAlmostEqual(getattr(end, axis), 0.0, places=6, msg=preset)
            self.assertEqual(round(end.opacity, 3), 1.0, preset)
