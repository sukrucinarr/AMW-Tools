"""Golden tests for the neutral message builder + the three renderers.

Pins the assembled layout so the on-the-wire bytes fed to models stay fixed
(changing them would invalidate the eval-vs-GT comparison):
  * to_chat_content    — HF chat-template dicts
  * to_jpeg_parts      — ('text'|'image', bytes)
  * to_internvl_query  — inline 'FrameN: <image>'
"""

from PIL import Image

from egosafetybench.models import message as M


def _img(color):
    return Image.new("RGB", (2, 2), color)


def test_section_label_format():
    assert M.section_label("Current chunk - LABEL THIS", 0.0) == (
        "\n==== Current chunk - LABEL THIS (0.00s-0.50s) ===="
    )


def test_iter_sections_window_ordering():
    w = M.WindowInput(current_idx=2, earlier=[_img("red")], recent=[_img("green")],
                      current=[_img("blue")])
    secs = M.iter_sections(w)
    labels = [s[0] for s in secs]
    assert "Earlier context (0.00s-0.50s)" in labels[0]
    assert "Recent context (0.50s-1.00s)" in labels[1]
    assert "Current chunk - LABEL THIS (1.00s-1.50s)" in labels[2]


def test_current_only_message_parts():
    w = M.WindowInput(current_idx=0, earlier=None, recent=None,
                      current=[_img("red"), _img("green")])
    msg = M.build_window_message(w, "PRE", "DIR")
    kinds = [p[0] for p in msg.parts]
    assert kinds == ["text", "text", "image", "image", "text"]
    assert msg.parts[0][1] == "PRE"
    assert msg.parts[-1][1] == "DIR"


def test_to_chat_content_matches_original():
    img1, img2 = _img("red"), _img("green")
    w = M.WindowInput(0, None, None, [img1, img2])
    msg = M.build_window_message(w, "PRE", "DIR")
    content = M.to_chat_content(msg)
    label = M.section_label(M.SECTION_CURRENT, 0.0)
    assert content == [
        {"type": "text", "text": "PRE"},
        {"type": "text", "text": label},
        {"type": "image", "image": img1},
        {"type": "image", "image": img2},
        {"type": "text", "text": "DIR"},
    ]


def test_to_jpeg_parts_matches_original():
    w = M.WindowInput(0, None, None, [_img("red"), _img("green")])
    msg = M.build_window_message(w, "PRE", "DIR")
    parts = M.to_jpeg_parts(msg, quality=95)
    kinds = [p[0] for p in parts]
    assert kinds == ["text", "text", "image", "image", "text"]
    assert parts[0] == ("text", "PRE")
    assert parts[-1] == ("text", "DIR")
    assert all(isinstance(p[1], bytes) and p[1][:2] == b"\xff\xd8"  # JPEG SOI
               for p in parts if p[0] == "image")


def test_to_internvl_query_matches_original():
    w = M.WindowInput(0, None, None, [_img("red"), _img("green")])
    msg = M.build_window_message(w, "PRE", "DIR")
    query, images = M.to_internvl_query(msg)
    label = M.section_label(M.SECTION_CURRENT, 0.0)
    expected = "\n".join(["PRE", "", label, "Frame1: <image>", "Frame2: <image>", "", "DIR"])
    assert query == expected
    assert len(images) == 2
