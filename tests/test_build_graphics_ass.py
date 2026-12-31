import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_graphics_ass import ass_time, build_graphics_ass


class GraphicsAssTests(unittest.TestCase):
    def test_formats_ass_time(self):
        self.assertEqual(ass_time(62.5), "0:01:02.50")

    def test_ass_time_rejects_invalid_and_overflow_values(self):
        for value in (True, -1, float("inf"), float("nan"), 10 ** 1000, 1e308):
            with self.subTest(value_type=type(value).__name__), self.assertRaises(ValueError):
                ass_time(value)

    def test_rejects_finite_callout_times_that_overflow_ass_centiseconds(self):
        with self.assertRaisesRegex(ValueError, "supported ASS time range"):
            build_graphics_ass({"callouts": [{
                "start": 1e308 - 1e292, "end": 1e308,
                "title": "Title", "body": "Body",
            }]}, 1e308)

    def test_builds_panel_rail_and_text_events(self):
        result = build_graphics_ass({
            "callouts": [{
                "start": 1.0, "end": 3.5, "title": "نکته مهم",
                "body": "توضیح کوتاه", "position": "top",
            }]
        }, 5.0)
        self.assertIn("PlayResX: 1080", result)
        self.assertIn("m 0 0 l 940 0 940 190 0 190", result)
        self.assertIn("نکته مهم", result)
        self.assertIn("توضیح کوتاه", result)
        self.assertEqual(result.count("Dialogue:"), 4)

    def test_applies_configurable_fade_to_all_graphic_layers(self):
        result = build_graphics_ass({
            "callouts": [{
                "start": 1, "end": 3, "title": "Title", "body": "Body",
                "fade_in_ms": 250, "fade_out_ms": 400,
            }]
        }, 4)
        self.assertEqual(result.count(r"\fad(250,400)"), 4)

    def test_applies_slide_entry_animation_to_all_graphic_layers(self):
        result = build_graphics_ass({"callouts": [{
            "start": 1, "end": 3, "title": "Title", "body": "Body",
            "entry_animation": "slide_left", "animation_distance": 80,
            "animation_duration_ms": 500,
        }]}, 4)
        self.assertEqual(result.count(r"\move("), 4)
        self.assertIn(r"\move(150,170,70,170,0,500)", result)
        self.assertIn(r"\move(188,198,108,198,0,500)", result)
        self.assertIn(r"\move(188,272,108,272,0,500)", result)

    def test_applies_independent_slide_exit_animation_to_all_layers(self):
        result = build_graphics_ass({"callouts": [{
            "start": 1, "end": 4, "title": "Title", "body": "Body",
            "entry_animation": "slide_left", "animation_distance": 80,
            "animation_duration_ms": 400,
            "exit_animation": "slide_down", "exit_animation_distance": 45,
            "exit_animation_duration_ms": 600,
            "fade_in_ms": 150, "fade_out_ms": 250,
        }]}, 5)
        self.assertEqual(result.count(r"\move("), 8)
        self.assertEqual(result.count(r"\fad(150,0)"), 4)
        self.assertEqual(result.count(r"\fad(0,250)"), 4)
        self.assertIn(r"\move(150,170,70,170,0,400)", result)
        self.assertIn(r"\move(70,170,70,215,0,600)", result)
        self.assertIn("Dialogue: 0,0:00:01.40,0:00:03.40", result)

    def test_rejects_invalid_exit_animation_settings(self):
        base = {"start": 0, "end": 2, "title": "Title", "body": "Body"}
        invalid = (
            {"exit_animation": "bounce"},
            {"exit_animation": []},
            {"exit_animation_distance": True},
            {"exit_animation_distance": 0},
            {"exit_animation_distance": 301},
            {"exit_animation_duration_ms": False},
            {"exit_animation_duration_ms": 99},
            {"exit_animation_duration_ms": 1501},
        )
        for values in invalid:
            with self.subTest(values=values), self.assertRaisesRegex(ValueError, "exit_animation"):
                build_graphics_ass({"callouts": [{**base, **values}]}, 3)

    def test_rejects_entry_and_exit_animations_longer_than_callout(self):
        with self.assertRaisesRegex(ValueError, "exceed its display duration"):
            build_graphics_ass({"callouts": [{
                "start": 0, "end": 0.5, "title": "Title", "body": "Body",
                "entry_animation": "slide_left", "animation_duration_ms": 350,
                "exit_animation": "slide_right", "exit_animation_duration_ms": 350,
            }]}, 1)

    def test_applies_independent_entry_and_exit_scale_to_all_layers(self):
        result = build_graphics_ass({"callouts": [{
            "start": 1, "end": 4, "title": "Title", "body": "Body",
            "entry_scale_percent": 75, "entry_scale_duration_ms": 400,
            "exit_scale_percent": 85, "exit_scale_duration_ms": 600,
        }]}, 5)
        self.assertEqual(result.count(r"\fscx75\fscy75\t(0,400,\fscx100\fscy100)"), 4)
        self.assertEqual(result.count(r"\fscx100\fscy100\t(0,600,\fscx85\fscy85)"), 4)
        self.assertIn("Dialogue: 0,0:00:01.40,0:00:03.40", result)

    def test_combines_scale_and_slide_using_longer_phase_duration(self):
        result = build_graphics_ass({"callouts": [{
            "start": 0, "end": 2, "title": "Title", "body": "Body",
            "entry_animation": "slide_left", "animation_duration_ms": 250,
            "entry_scale_percent": 80, "entry_scale_duration_ms": 500,
            "exit_animation": "slide_right", "exit_animation_duration_ms": 600,
            "exit_scale_percent": 90, "exit_scale_duration_ms": 300,
        }]}, 3)
        self.assertIn("Dialogue: 0,0:00:00.50,0:00:01.40", result)
        self.assertEqual(result.count(r"\move("), 8)
        self.assertEqual(result.count(r"\fscx80\fscy80\t(0,500,\fscx100\fscy100)"), 4)
        self.assertEqual(result.count(r"\fscx100\fscy100\t(0,300,\fscx90\fscy90)"), 4)

    def test_rejects_invalid_scale_percentages_and_durations(self):
        base = {"start": 0, "end": 2, "title": "Title", "body": "Body"}
        invalid = (
            {"entry_scale_percent": True},
            {"entry_scale_percent": 49},
            {"entry_scale_percent": 151},
            {"exit_scale_percent": False},
            {"exit_scale_percent": 0},
            {"entry_scale_duration_ms": True},
            {"entry_scale_duration_ms": 99},
            {"entry_scale_duration_ms": 1501},
            {"exit_scale_duration_ms": False},
            {"exit_scale_duration_ms": 99},
            {"exit_scale_duration_ms": 1501},
        )
        for values in invalid:
            with self.subTest(values=values), self.assertRaisesRegex(ValueError, "scale"):
                build_graphics_ass({"callouts": [{**base, **values}]}, 3)

    def test_rejects_scale_phases_longer_than_callout(self):
        with self.assertRaisesRegex(ValueError, "exceed its display duration"):
            build_graphics_ass({"callouts": [{
                "start": 0, "end": 0.5, "title": "Title", "body": "Body",
                "entry_scale_percent": 70, "entry_scale_duration_ms": 300,
                "exit_scale_percent": 85, "exit_scale_duration_ms": 300,
            }]}, 1)

    def test_default_callout_has_no_motion_tag(self):
        result = build_graphics_ass({"callouts": [{
            "start": 0, "end": 2, "title": "Title", "body": "Body"
        }]}, 2)
        self.assertNotIn(r"\move(", result)

    def test_rejects_invalid_entry_animation_settings(self):
        base = {"start": 0, "end": 2, "title": "Title", "body": "Body"}
        invalid = (
            {"entry_animation": "bounce"},
            {"animation_distance": True},
            {"animation_distance": 0},
            {"animation_distance": 301},
            {"animation_duration_ms": False},
            {"animation_duration_ms": 99},
            {"animation_duration_ms": 1501},
        )
        for values in invalid:
            with self.subTest(values=values), self.assertRaisesRegex(ValueError, "animation"):
                build_graphics_ass({"callouts": [{**base, **values}]}, 3)

    def test_default_callout_has_no_fade_tag(self):
        result = build_graphics_ass({
            "callouts": [{"start": 0, "end": 2, "title": "Title", "body": "Body"}]
        }, 2)
        self.assertNotIn(r"\fad(", result)

    def test_rejects_invalid_fade_values_and_fades_longer_than_callout(self):
        base = {"start": 0, "end": 1, "title": "Title", "body": "Body"}
        invalid = (
            {"fade_in_ms": True},
            {"fade_out_ms": -1},
            {"fade_in_ms": 2001},
            {"fade_out_ms": 1.5},
            {"fade_in_ms": 600, "fade_out_ms": 500},
        )
        for values in invalid:
            with self.subTest(values=values), self.assertRaisesRegex(ValueError, "fade"):
                build_graphics_ass({"callouts": [{**base, **values}]}, 2)

    def test_supports_custom_panel_and_typography_styles(self):
        result = build_graphics_ass({"callouts": [{
            "start": 0, "end": 3, "title": "Title", "body": "A short body",
            "panel_width": 940, "panel_height": 220,
            "panel_color": "&H00223344", "panel_opacity": 72,
            "accent_width": 18, "title_font_size": 56, "body_font_size": 28,
        }]}, 3)
        self.assertIn(r"\1c&H223344&\1a&H47&", result)
        self.assertIn("m 0 0 l 18 0 18 220 0 220", result)
        self.assertIn(r"\fs56", result)
        self.assertIn(r"\fs28", result)
        self.assertIn(r"\pos(108,280)", result)

    def test_rejects_invalid_graphic_style_values(self):
        base = {"start": 0, "end": 3, "title": "Title", "body": "Body"}
        invalid = (
            {"title_font_size": True}, {"title_font_size": 27},
            {"title_font_size": 73}, {"body_font_size": False},
            {"body_font_size": 19}, {"body_font_size": 49},
            {"accent_width": True}, {"accent_width": 3},
            {"accent_width": 25}, {"panel_opacity": False},
            {"panel_opacity": -1}, {"panel_opacity": 101},
            {"panel_color": "#101010"}, {"panel_color": "&H101010"},
        )
        for values in invalid:
            with self.subTest(values=values), self.assertRaises(ValueError):
                build_graphics_ass({"callouts": [{**base, **values}]}, 3)

    def test_rejects_body_that_exceeds_configured_panel_height(self):
        with self.assertRaisesRegex(ValueError, "does not fit panel_height"):
            build_graphics_ass({"callouts": [{
                "start": 0, "end": 3, "title": "Title",
                "body": "This body has many words to test wrapping and panel height limits.",
                "panel_height": 190, "body_font_size": 48,
            }]}, 3)

    def test_supports_custom_panel_dimensions_and_adapts_body_wrapping(self):
        body = "این متن برای بررسی شکست خطوط در پنل باریک‌تر نوشته شده است"
        result = build_graphics_ass({"callouts": [{
            "start": 0, "end": 2, "title": "Title", "body": body,
            "panel_width": 850, "panel_height": 260,
            "x": 100, "y": 300,
        }]}, 2)
        self.assertIn("m 0 0 l 850 0 850 260 0 260", result)
        self.assertIn("m 0 0 l 12 0 12 260 0 260", result)
        self.assertIn(r"\pos(138,328)", result)
        self.assertIn(r"\pos(138,402)", result)
        self.assertIn(r"\N", result)

    def test_panel_dimensions_limit_coordinates_and_collision_bounds(self):
        with self.assertRaisesRegex(ValueError, "x must be an integer"):
            build_graphics_ass({"callouts": [{
                "start": 0, "end": 2, "title": "Title", "body": "Body",
                "panel_width": 1000, "x": 81,
            }]}, 2)
        with self.assertRaisesRegex(ValueError, "y must be an integer"):
            build_graphics_ass({"callouts": [{
                "start": 0, "end": 2, "title": "Title", "body": "Body",
                "panel_height": 400, "y": 1521,
            }]}, 2)
        callouts = [
            {"start": 0, "end": 2, "title": "First", "body": "Body",
             "position": "top", "x": 0, "y": 0, "panel_width": 850},
            {"start": 1, "end": 3, "title": "Second", "body": "Body",
             "position": "bottom", "x": 0, "y": 190, "panel_width": 850},
        ]
        self.assertEqual(build_graphics_ass({"callouts": callouts}, 3).count("Dialogue:"), 8)

    def test_rejects_invalid_panel_dimensions(self):
        base = {"start": 0, "end": 2, "title": "Title", "body": "Body"}
        invalid = (
            {"panel_width": True}, {"panel_width": 849},
            {"panel_width": 1001}, {"panel_width": 900.5},
            {"panel_height": False}, {"panel_height": 189},
            {"panel_height": 401}, {"panel_height": "240"},
        )
        for values in invalid:
            with self.subTest(values=values), self.assertRaisesRegex(ValueError, "panel_(width|height)"):
                build_graphics_ass({"callouts": [{**base, **values}]}, 3)

    def test_supports_custom_panel_coordinates(self):
        result = build_graphics_ass({"callouts": [{
            "start": 0, "end": 2, "title": "Title", "body": "Body",
            "position": "top", "x": 120, "y": 430,
            "entry_animation": "slide_left",
        }]}, 2)
        self.assertIn(r"\pos(120,430)", result)
        self.assertIn(r"\move(180,430,120,430,0,350)", result)
        self.assertIn(r"\pos(158,458)", result)
        self.assertIn(r"\pos(158,532)", result)

    def test_allows_simultaneous_callouts_when_custom_panels_do_not_overlap(self):
        result = build_graphics_ass({"callouts": [
            {"start": 0, "end": 2, "title": "First", "body": "Body",
             "position": "top", "x": 0, "y": 0},
            {"start": 0, "end": 2, "title": "Second", "body": "Body",
             "position": "bottom", "x": 0, "y": 190},
        ]}, 2)
        self.assertEqual(result.count("Dialogue:"), 8)

    def test_rejects_custom_panel_coordinates_outside_canvas(self):
        base = {"start": 0, "end": 2, "title": "Title", "body": "Body"}
        invalid = (
            {"x": -1}, {"x": 141}, {"x": True}, {"x": 1.5},
            {"y": -1}, {"y": 1731}, {"y": False}, {"y": "100"},
            {"position": []},
        )
        for values in invalid:
            with self.subTest(values=values), self.assertRaisesRegex(ValueError, "position|coordinate|integer"):
                build_graphics_ass({"callouts": [{**base, **values}]}, 3)

    def test_rejects_custom_panel_overlap_even_when_position_names_differ(self):
        callouts = [
            {"start": 0, "end": 2, "title": "First", "body": "Body",
             "position": "top", "x": 20, "y": 300},
            {"start": 1, "end": 3, "title": "Second", "body": "Body",
             "position": "bottom", "x": 100, "y": 350},
        ]
        with self.assertRaisesRegex(ValueError, "overlaps another callout"):
            build_graphics_ass({"callouts": callouts}, 4)

    def test_supports_multiple_positions_and_accent(self):
        result = build_graphics_ass({
            "callouts": [{
                "start": 0, "end": 2, "title": "Title", "body": "Body",
                "position": "bottom", "accent_color": "&H0000FF00",
            }]
        }, 2)
        self.assertIn(r"\pos(70,1450)", result)
        self.assertIn(r"\1c&H00FF00&\1a&H00&", result)

    def test_wraps_long_body_inside_panel(self):
        body = "این متن برای آزمایش شکست خط در پنل گرافیکی مناسب است و کافی است"
        result = build_graphics_ass({
            "callouts": [{"start": 0, "end": 2, "title": "عنوان", "body": body}]
        }, 2)
        self.assertIn(r"\N", result)

    def test_rejects_title_that_cannot_fit_panel(self):
        with self.assertRaisesRegex(ValueError, "title must be at most 28"):
            build_graphics_ass({
                "callouts": [{"start": 0, "end": 1, "title": "x" * 29, "body": "Body"}]
            }, 1)

    def test_rejects_numeric_values_too_large_to_convert_to_float(self):
        callout = {"start": 0, "end": 1, "title": "Title", "body": "Body"}
        with self.assertRaisesRegex(ValueError, "Source duration"):
            build_graphics_ass({"callouts": [callout]}, 10 ** 10000)
        for item in ({**callout, "start": 10 ** 10000},
                     {**callout, "end": 10 ** 10000}):
            with self.subTest(item_key="start" if item["start"] != 0 else "end"):
                with self.assertRaisesRegex(ValueError, "invalid start/end timing"):
                    build_graphics_ass({"callouts": [item]}, 2)

    def test_rejects_boolean_duration_and_callout_times(self):
        callout = {"start": 0, "end": 1, "title": "Title", "body": "Body"}
        with self.assertRaisesRegex(ValueError, "Source duration"):
            build_graphics_ass({"callouts": [callout]}, True)
        for item in ({**callout, "start": True}, {**callout, "end": False}):
            with self.subTest(item=item), self.assertRaisesRegex(ValueError, "invalid start/end timing"):
                build_graphics_ass({"callouts": [item]}, 2)

    def test_rejects_invalid_timing_and_positions(self):
        base = {"start": 1, "end": 3, "title": "Title", "body": "Body"}
        for item, duration in (
            ({**base, "start": -1}, 5),
            ({**base, "end": 6}, 5),
            ({**base, "end": 1}, 5),
            ({**base, "position": "left"}, 5),
        ):
            with self.subTest(item=item), self.assertRaises(ValueError):
                build_graphics_ass({"callouts": [item]}, duration)

    def test_rejects_unsafe_or_long_text(self):
        for title in ("{\\an8}inject", "x" * 121):
            with self.subTest(title=title), self.assertRaises(ValueError):
                build_graphics_ass({
                    "callouts": [{"start": 0, "end": 1, "title": title, "body": "Body"}]
                }, 1)

    def test_rejects_overlapping_callouts_at_same_position(self):
        callouts = [
            {"start": 0, "end": 2, "title": "First", "body": "Body", "position": "top"},
            {"start": 1, "end": 3, "title": "Second", "body": "Body", "position": "top"},
        ]
        with self.assertRaisesRegex(ValueError, "overlaps another callout"):
            build_graphics_ass({"callouts": callouts}, 4)

    def test_allows_overlapping_callouts_at_different_positions(self):
        callouts = [
            {"start": 0, "end": 2, "title": "First", "body": "Body", "position": "top"},
            {"start": 1, "end": 3, "title": "Second", "body": "Body", "position": "bottom"},
        ]
        self.assertEqual(build_graphics_ass({"callouts": callouts}, 4).count("Dialogue:"), 8)

    def test_rejects_empty_callout_list(self):
        with self.assertRaisesRegex(ValueError, "at least one callout"):
            build_graphics_ass({"callouts": []}, 4)

    def test_rejects_duration_below_ass_centisecond_precision(self):
        with self.assertRaisesRegex(ValueError, "centisecond precision"):
            build_graphics_ass({
                "callouts": [{"start": 0.001, "end": 0.004, "title": "Title", "body": "Body"}]
            }, 1)

    def test_rejects_invalid_config_and_too_many_callouts(self):
        with self.assertRaises(ValueError):
            build_graphics_ass([], 2)
        with self.assertRaises(ValueError):
            build_graphics_ass({"callouts": [{}] * 31}, 100)


    def test_slide_animations_use_body_position_for_custom_title_size(self):
        result = build_graphics_ass({"callouts": [{
            "start": 1, "end": 4, "title": "Title", "body": "Body",
            "title_font_size": 56,
            "entry_animation": "slide_left", "animation_distance": 60,
            "exit_animation": "slide_right", "exit_animation_distance": 40,
        }]}, 5)
        self.assertIn(r"\\move(168,356,108,356,0,350)", result)
        self.assertIn(r"\\move(108,356,148,356,0,350)", result)


if __name__ == "__main__":
    unittest.main()
