from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import run_stream_eval as serial


def test_single_frame_qwen_chunk_is_padded_before_request(tmp_path):
    runner = serial.UnifiedInferenceRunner.__new__(serial.UnifiedInferenceRunner)
    runner.model_name = "qwen3_vl"
    chunk = str(tmp_path / "chunk.mp4")

    with patch.object(serial, "ensure_video_min_frames", return_value="padded.mp4") as ensure:
        content, answer_window = runner._build_user_content(
            stream_chunk=chunk,
            sample_id="sample",
            chunk_start_seconds=0,
            chunk_duration_seconds=1,
            chunk_model_fps=2,
            use_max_frames=False,
            is_focus_chunk=False,
            new_events=[],
            answer_window=0,
        )

    ensure.assert_called_once_with(chunk)
    assert content[0]["video"] == "padded.mp4"
    assert answer_window == 0


def test_min_frame_padding_keeps_aura_cache_namespace(tmp_path):
    source = tmp_path / "clip.mp4"
    source.touch()
    output = tmp_path / "clip_aura2f.mp4"

    def probe(path):
        if path == str(source):
            return {"duration": 0.5, "video": {"total_frames": 1, "fps": 2}}
        if path == str(output) and output.exists():
            return {"duration": 1, "video": {"total_frames": 2, "fps": 2}}
        return {"video": {"total_frames": 0}}

    def ffmpeg(command, check):
        Path(command[-1]).write_bytes(b"padded")

    with patch.object(serial, "probe_video", side_effect=probe), patch.object(
        serial.subprocess, "run", side_effect=ffmpeg,
    ) as run:
        result = serial.native_aura_ensure_min_frames(str(source))

    assert result == str(output)
    assert "tpad=stop_mode=clone" in run.call_args.args[0][run.call_args.args[0].index("-vf") + 1]
