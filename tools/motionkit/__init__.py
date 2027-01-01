"""Logo Motion Kit — vector animation engine."""
from .animate import animated_svg, frame_svg
from .presets import MotionParams, frame_state, load_catalog
from .render import export_video, export_gif, export_png_sequence, export_sprite
from .svg_utils import Spec, load_spec, audit_report

__all__ = [
    "animated_svg", "frame_svg", "MotionParams", "frame_state", "load_catalog",
    "export_video", "export_gif", "export_png_sequence", "export_sprite",
    "Spec", "load_spec", "audit_report",
]
