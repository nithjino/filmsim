from __future__ import annotations

import numpy as np
import pytest
import tifffile
from PIL import Image

from filmsim.io.raw import ImageLoadError, load_image, srgb_to_linear


def _ramp(h=40, w=60):
    x = np.linspace(0, 1, w, dtype=np.float32)
    return np.stack([np.tile(x, (h, 1))] * 3, axis=-1)


def test_tiff16_is_linearised_and_clip_flagged(tmp_path):
    arr = (_ramp() * 65535).astype(np.uint16)
    p = tmp_path / "a.tif"
    tifffile.imwrite(p, arr, photometric="rgb")
    img = load_image(p)
    assert img.data.shape == (40, 60, 3) and img.data.dtype == np.float32
    assert img.data[0, 30, 0] == pytest.approx(float(srgb_to_linear(np.float32(30 / 59))), abs=1e-3)
    assert img.clipped[:, -1].all() and not img.clipped[:, 0].any()


def test_png8_and_custom_wb(tmp_path):
    p = tmp_path / "a.png"
    Image.fromarray((_ramp() * 255).astype(np.uint8)).save(p)
    a = load_image(p)
    b = load_image(p, "custom", (2.0, 1.0, 0.5))
    assert np.allclose(b.data[..., 0], a.data[..., 0] * 2.0)


def test_float_tiff_is_scene_linear(tmp_path):
    p = tmp_path / "f.tif"
    tifffile.imwrite(p, _ramp() * 4.0, photometric="rgb")
    img = load_image(p)
    assert img.data.max() == pytest.approx(4.0)


def test_missing_and_unsupported(tmp_path):
    with pytest.raises(ImageLoadError):
        load_image(tmp_path / "nope.arw")
    (tmp_path / "x.xyz").write_text("x")
    with pytest.raises(ImageLoadError):
        load_image(tmp_path / "x.xyz")


@pytest.mark.parametrize("name", ["x.tif", "x.png", "x.jpg", "x.raf"])
def test_a_damaged_file_says_so(tmp_path, name):
    (tmp_path / name).write_bytes(b"nothing")
    with pytest.raises(ImageLoadError):
        load_image(tmp_path / name)


def test_save_image_formats(tmp_path):
    import numpy as np
    import pytest
    import tifffile
    from PIL import Image

    from filmsim.io.export import ExportError, save_image

    rgb = np.linspace(0, 1, 40 * 30 * 3, dtype=np.float32).reshape(30, 40, 3)
    rgb[0, 0] = np.nan  # must not crash the writer
    for name, fmt in (("a.png", "PNG"), ("a.jpg", "JPEG"), ("a.JPEG", "JPEG")):
        save_image(tmp_path / name, rgb)
        with Image.open(tmp_path / name) as im:
            assert im.format == fmt and im.size == (40, 30) and im.mode == "RGB"
    save_image(tmp_path / "a.tif", rgb)
    t = tifffile.imread(tmp_path / "a.tif")
    assert t.dtype == np.uint16 and t.shape == (30, 40, 3)
    with pytest.raises(ExportError):
        save_image(tmp_path / "a.webp", rgb)
