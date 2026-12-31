from fractions import Fraction

import pytest

from scripts.export_timeline_subtitles import build_srt


def project(cues=None):
    return {
        "schema": "kaveh-video-timeline",
        "schema_version": 1,
        "project": {
            "duration_frames": 100,
            "frame_rate": {"numerator": 25, "denominator": 1},
        },
        "tracks": [
            {"id": "T1", "type": "subtitle", "clips": cues or []},
        ],
    }


def cue(cue_id="sub-1", start=0, end=25, text="سلام"):
    return {
        "id": cue_id,
        "timeline_in_frame": start,
        "timeline_out_frame": end,
        "text": text,
    }


def test_exports_persian_subtitles_with_frame_accurate_timestamps():
    result = build_srt(project([cue(), cue("sub-2", 25, 50, "دنیا")]))
    assert result == (
        "1\n00:00:00,000 --> 00:00:01,000\nسلام\n\n"
        "2\n00:00:01,000 --> 00:00:02,000\nدنیا\n"
    )


def test_sorts_cues_by_timeline_position():
    result = build_srt(project([cue("later", 25, 50, "دوم"), cue("first", 0, 25, "اول")]))
    assert result.index("اول") < result.index("دوم")


def test_preserves_multiline_subtitle_text():
    assert "خط اول\nخط دوم" in build_srt(project([cue(text="خط اول\r\nخط دوم")]))


def test_missing_subtitle_track_returns_empty_srt():
    payload = project()
    payload["tracks"] = [{"id": "V1", "clips": []}]
    assert build_srt(payload) == ""


@pytest.mark.parametrize("bad_cue", [
    cue(start=-1),
    cue(start=20, end=20),
    cue(end=101),
    cue(text="  "),
    {**cue(), "id": ""},
    {**cue(), "timeline_in_frame": True},
])
def test_rejects_invalid_subtitle_cues(bad_cue):
    with pytest.raises(ValueError):
        build_srt(project([bad_cue]))


def test_rejects_duplicate_subtitle_ids():
    with pytest.raises(ValueError, match="unique"):
        build_srt(project([cue(), cue()]))


def test_uses_fractional_frame_rate_without_float_drift():
    payload = project([cue(start=30, end=60)])
    payload["project"]["frame_rate"] = {"numerator": 30000, "denominator": 1001}
    result = build_srt(payload)
    assert "00:00:01,001 --> 00:00:02,002" in result
