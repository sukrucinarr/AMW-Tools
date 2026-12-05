import base64
from concurrent.futures import ThreadPoolExecutor
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import save_core as core
from reference_format import restore, wrap_for_test


def path_helper(prefix, root, width, height):
    prefix = prefix.replace("%width%", str(width)).replace("%height%", str(height))
    target = Path(root) / prefix
    target.parent.mkdir(parents=True, exist_ok=True)
    return str(target.parent), target.name, 1, str(target.parent.relative_to(root)) if target.parent != Path(root) else "", prefix


class FormatTests(unittest.TestCase):
    def test_published_design_example_is_byte_exact(self):
        example = json.loads((Path(__file__).resolve().parents[1] / "format-example.json").read_text(encoding="utf-8"))
        png = base64.b64decode(example["png_base64"])
        output = io.BytesIO()
        core.write_cesv(output, memoryview(png), mask=example["mask"])
        self.assertEqual(output.getvalue(), base64.b64decode(example["cesv_base64"]))
        self.assertEqual(restore(output.getvalue()), png)

    def test_fixed_interoperability_vectors(self):
        vectors = json.loads((Path(__file__).parent / "fixtures" / "cesv-v1.json").read_text(encoding="utf-8"))
        for vector in vectors:
            with self.subTest(vector["name"]):
                png = base64.b64decode(vector["png_base64"])
                packet = base64.b64decode(vector["cesv_base64"])
                out = io.BytesIO()
                core.write_cesv(out, memoryview(png), mask=vector["mask"])
                self.assertEqual(out.getvalue(), packet)
                self.assertEqual(restore(packet), png)
                with Image.open(io.BytesIO(png)) as image:
                    self.assertEqual(image.mode, vector["mode"])
                    self.assertEqual(json.loads(image.info["workflow"]), vector["workflow"])

    def test_corruption_unknown_versions_and_invalid_png_are_rejected(self):
        pixels = np.arange(27, dtype=np.uint8).reshape((3, 3, 3))
        with core.encode_png(pixels, None) as buffer:
            png = buffer.getvalue()
        packet = wrap_for_test(png)
        bad = [packet[:-1], packet + b"x", b"x" + packet[1:]]
        for offset, value in [(4, 2), (5, 0), (6, 1), (15, 0), (16, packet[16] ^ 1), (60, packet[60] ^ 1)]:
            altered = bytearray(packet); altered[offset] = value; bad.append(bytes(altered))
        bad.append(wrap_for_test(png[:-12]))
        corrupt_crc = bytearray(png); corrupt_crc[29] ^= 1
        bad.append(wrap_for_test(bytes(corrupt_crc)))
        for value in bad:
            with self.subTest(value=value[:20]), self.assertRaises((ValueError, OSError)):
                restore(value)

    def test_conversion_matches_native_quantization_and_does_not_mutate(self):
        for dtype in [np.float16, np.float32, np.float64]:
            original = np.array([[[-0.1, 0.5, 1.1], [0, 0.003, 0.999]]], dtype=dtype)
            before = original.copy()
            np.testing.assert_array_equal(core.to_pixels(original), np.clip(original * 255, 0, 255).astype(np.uint8))
            np.testing.assert_array_equal(original, before)
        self.assertEqual(core.to_pixels(np.ones((2, 2, 1), np.float32)).shape, (2, 2))
        for invalid in [np.full((1, 1, 3), np.nan), np.full((1, 1, 3), np.inf), np.ones((1, 1, 3), np.uint8)]:
            with self.assertRaises(ValueError): core.to_pixels(invalid)

    def test_metadata_round_trip_disabled_and_validation(self):
        prompt = {"1": {"class_type": "测试", "inputs": {"text": "中文提示词"}}}
        extra = {"workflow": {"nodes": [{"title": "工作流"}]}}
        before = json.dumps([prompt, extra], ensure_ascii=False)
        for disabled in [False, True]:
            metadata = core.prepare_metadata(prompt, extra, disabled)
            with core.encode_png(np.array([[[1, 2, 3, 4]]], np.uint8), metadata) as buffer:
                with Image.open(buffer) as image:
                    image.load()
                    self.assertEqual(image.getpixel((0, 0)), (1, 2, 3, 4))
                    if disabled: self.assertEqual(image.info, {})
                    else:
                        self.assertEqual(json.loads(image.info["prompt"]), prompt)
                        self.assertEqual(json.loads(image.info["workflow"]), extra["workflow"])
        self.assertEqual(json.dumps([prompt, extra], ensure_ascii=False), before)
        for extra_value in [{"bad": object()}, {"bad": float("nan")}, {"prompt": {}}, {"": {}}, {"bad\x00": {}}, []]:
            with self.assertRaises((TypeError, ValueError)):
                core.prepare_metadata(prompt, extra_value)
        self.assertIsNone(core.prepare_metadata(object(), object(), True))
        with patch.object(core, "MAX_METADATA_BYTES", 10), self.assertRaises(ValueError):
            core.prepare_metadata(prompt)

    def test_shape_limits_and_bounded_png_encoding(self):
        self.assertEqual(core.validate_shape((257, 1, 1, 3)), (257, 1, 1, 3))
        self.assertEqual(core.validate_shape((1, 8192, 8192, 4)), (1, 8192, 8192, 4))
        for shape in [(0, 1, 1, 3), (1, 0, 1, 3), (1, 8193, 8192, 3), (1, 1, 1, 2), (1, 1, 3)]:
            with self.subTest(shape=shape), self.assertRaises(ValueError): core.validate_shape(shape)
        with patch.object(core, "MAX_PNG_BYTES", 32), self.assertRaises(ValueError):
            core.encode_png(np.zeros((2, 2, 3), np.uint8), None)

    def test_short_writes_are_completed_and_zero_progress_fails(self):
        class ShortWriter(io.BytesIO):
            def write(self, data): return super().write(data[:3])
        stream = ShortWriter()
        core.write_all(stream, b"0123456789")
        self.assertEqual(stream.getvalue(), b"0123456789")
        for invalid in [0, None, -1, 100]:
            with self.assertRaises(OSError): core.write_all(Mock(write=Mock(return_value=invalid)), b"abc")


class SavingTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name) / "output"
        self.root.mkdir()
        self.images = np.linspace(0, 1, 4 * 3 * 3 * 3, dtype=np.float32).reshape((4, 3, 3, 3))

    def save(self, images=None, prefix="ComfyUI", **kwargs):
        return core.save_batch(self.images if images is None else images, self.root, prefix, path_helper, **kwargs)

    def test_batch_order_names_and_input_are_preserved(self):
        before = self.images.copy()
        events = []
        result = self.save(prefix="中文/shot_%batch_num%_%width%x%height%", notify=events.append)
        self.assertEqual(result["status"], "complete")
        self.assertEqual([file["index"] for file in result["files"]], [0, 1, 2, 3])
        self.assertEqual(result["files"][2]["filename"], "shot_2_3x3_00003_.png.enc")
        self.assertEqual([event["event"] for event in events], ["start", "saved", "saved", "saved", "saved", "complete"])
        self.assertEqual(events[0]["saved_count"], 0)
        for file in result["files"]:
            data = (self.root / file["subfolder"] / file["filename"]).read_bytes()
            self.assertEqual(file["bytes"], len(data))
            with Image.open(io.BytesIO(restore(data))) as image:
                np.testing.assert_array_equal(np.array(image), np.clip(self.images[file["index"]] * 255, 0, 255).astype(np.uint8))
        np.testing.assert_array_equal(self.images, before)
        self.assertEqual(list(self.root.rglob("*.part")), [])
        self.assertEqual(list(self.root.rglob("*.png")), [])

    def test_concurrent_writers_never_overwrite(self):
        image = self.images[:1]
        with ThreadPoolExecutor(max_workers=6) as workers:
            results = list(workers.map(lambda _: self.save(image), range(12)))
        names = [result["files"][0]["filename"] for result in results]
        self.assertEqual(len(set(names)), 12)
        self.assertEqual(len(list(self.root.glob("*.enc"))), 12)
        for name in names: restore((self.root / name).read_bytes())
        self.assertEqual(list(self.root.glob("*.part")), [])

    def test_partial_failure_is_reported_and_preserves_completed_files(self):
        images = self.images.copy(); images[2, 0, 0, 0] = np.nan
        events = []
        with self.assertRaisesRegex(core.SaveBatchError, "第 3 张保存失败，已保留 2 / 4"):
            self.save(images, notify=events.append)
        self.assertEqual(len(list(self.root.glob("*.enc"))), 2)
        self.assertEqual(events[-1]["status"], "failed")
        self.assertEqual(events[-1]["saved_count"], 2)
        self.assertEqual(len(events[-1]["files"]), 2)
        self.assertEqual(list(self.root.glob("*.part")), [])

    def test_cancellation_retains_committed_file_and_original_exception(self):
        events = []
        def check():
            if list(self.root.glob("*.enc")): raise InterruptedError("stop")
        with self.assertRaises(InterruptedError): self.save(check_interrupt=check, notify=events.append)
        self.assertEqual(events[-1]["status"], "cancelled")
        self.assertEqual(events[-1]["saved_count"], 1)
        self.assertEqual(len(list(self.root.glob("*.enc"))), 1)
        self.assertEqual(list(self.root.glob("*.part")), [])

    def test_cancel_during_packet_write_removes_temporary(self):
        calls = 0
        def check():
            nonlocal calls
            calls += 1
            if calls == 8: raise InterruptedError("stop")
        with patch.object(core, "CHUNK_BYTES", 16), self.assertRaises(InterruptedError): self.save(check_interrupt=check)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_write_flush_and_publish_errors_leave_no_final_or_temporary(self):
        def fail_write(stream, *args, **kwargs):
            stream.write(b"CESV")
            raise OSError("disk full")
        for operation, replacement in [("write_cesv", fail_write), ("publish_no_replace", Mock(side_effect=PermissionError("denied")))]:
            with self.subTest(operation=operation), patch.object(core, operation, replacement), self.assertRaises(core.SaveBatchError):
                self.save(self.images[:1])
            self.assertEqual(list(self.root.iterdir()), [])
        with patch.object(core.os, "fsync", side_effect=OSError("flush failed")), self.assertRaises(core.SaveBatchError):
            self.save(self.images[:1])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_hardlink_publication_and_cleanup_warning(self):
        original_unlink = Path.unlink
        def fail_cleanup(path, *args, **kwargs):
            if path.name.endswith(".part"): raise PermissionError("cleanup denied")
            return original_unlink(path, *args, **kwargs)
        with patch.object(core, "publish_no_replace", os.link), patch.object(Path, "unlink", fail_cleanup), self.assertLogs(core.LOG, level="WARNING"):
            result = self.save(self.images[:1])
        self.assertEqual(result["saved_count"], 1)
        self.assertIn("清理失败", result["warnings"][0])
        restore((self.root / result["files"][0]["filename"]).read_bytes())
        self.assertEqual(len(list(self.root.glob("*.part"))), 1)

    def test_notification_failure_does_not_fail_saving(self):
        with self.assertLogs(core.LOG, level="WARNING"):
            result = self.save(notify=Mock(side_effect=OSError("connection closed")))
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["saved_count"], 4)
        self.assertEqual(len(result["warnings"]), 1)

    def test_preflight_rejects_bad_paths_and_metadata_before_files(self):
        for prefix in ["", "../outside", "a/../b", "/absolute", "C:\\outside", "\\\\server\\share", "a//b", "a/", "x\x00"]:
            with self.subTest(prefix=prefix), self.assertRaises(core.SaveBatchError): self.save(prefix=prefix)
        with self.assertRaises(core.SaveBatchError): self.save(prompt={"bad": object()})
        self.assertEqual(list(self.root.iterdir()), [])

    def test_symlink_cannot_escape_output(self):
        outside = Path(self.directory.name) / "outside"; outside.mkdir()
        try: (self.root / "link").symlink_to(outside, target_is_directory=True)
        except OSError as error: self.skipTest(f"Symlink creation unavailable: {error}")
        with self.assertRaises(core.SaveBatchError): self.save(prefix="link/image")
        self.assertEqual(list(outside.iterdir()), [])

    def test_previous_png_buffer_is_closed_before_next_image(self):
        buffers = []
        original_encode = core.encode_png
        def encode(pixels, metadata):
            buffer = original_encode(pixels, metadata); buffers.append(buffer); return buffer
        def convert(image):
            self.assertTrue(all(buffer.closed for buffer in buffers))
            return image
        with patch.object(core, "encode_png", encode): self.save(convert=convert)
        self.assertTrue(all(buffer.closed for buffer in buffers))


if __name__ == "__main__":
    unittest.main()
