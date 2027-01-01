from __future__ import annotations

import json
import os

import numpy as np
import pytest

from conftest import REPO
from filmsim.presets import jsonio
from filmsim.presets.library import Library, load_file, write_atomic

BUILTINS = sorted((REPO / "presets").glob("*/*.json"))


@pytest.mark.parametrize("path", BUILTINS, ids=lambda p: p.stem)
def test_builtins_are_canonical(path):
    text = path.read_text(encoding="utf-8")
    assert jsonio.format_preset(json.loads(text)) == text


@pytest.mark.parametrize("path", BUILTINS, ids=lambda p: p.stem)
def test_round_trip_load_save_load(path, tmp_path):
    lib = Library()
    e = load_file(path)
    out = tmp_path / path.name
    write_atomic(out, jsonio.format_preset(e.data))
    e2 = load_file(out)
    assert e2.data == e.data
    # saving again gives identical bytes
    assert jsonio.format_preset(e2.data).encode() == out.read_bytes()
    assert lib.resolve(e.id).model == lib.resolve(e.id).model


def test_key_order_follows_model():
    data = {"inherits": None, "id": "x-y", "type": "development", "schema_version": 1,
            "time_scale": 1.5, "process": "C-41", "zz_unknown": 1}
    text = jsonio.format_preset(data)
    keys = list(json.loads(text))
    assert keys == ["schema_version", "type", "id", "inherits", "process", "time_scale", "zz_unknown"]


def test_floats_shortest_round_trip():
    assert jsonio.dumps({"a": 0.1, "b": 1.0, "c": 3, "d": 1e-7}) == '{ "a": 0.1, "b": 1.0, "c": 3, "d": 1e-07 }\n'


def test_numpy_floats_are_saved_as_plain_numbers():
    text = jsonio.dumps({"a": np.float64(1.0), "b": [np.float64(0.1), 2.0]})
    assert text == jsonio.dumps({"a": 1.0, "b": [0.1, 2.0]}) and json.loads(text) == {"a": 1.0, "b": [0.1, 2.0]}


def test_jsonc_comments_and_trailing_commas():
    text = """{
      // line comment
      "a": "not // a comment", /* block
      comment */ "b": [1, 2, 3,],
    }"""
    assert jsonio.loads(text) == {"a": "not // a comment", "b": [1, 2, 3]}


def test_strict_json_saved_with_trailing_newline():
    text = jsonio.dumps({"a": [1, 2]})
    assert text.endswith("\n") and "//" not in text
    json.loads(text)


def test_session_override_keys_ordered():
    data = {"schema_version": 1, "type": "session", "id": "s",
            "overrides": {"stock": {"box_iso": 200, "kind": "film"}}}
    text = jsonio.format_preset(data)
    ov = json.loads(text)["overrides"]["stock"]
    assert list(ov) == ["kind", "box_iso"]


def test_a_new_file_has_the_usual_rights_and_a_replaced_one_keeps_its_own(tmp_path):
    import stat

    (tmp_path / "plain").write_text("")
    f, rights = tmp_path / "a.json", lambda p: stat.S_IMODE(p.stat().st_mode)
    write_atomic(f, "{}")
    assert rights(f) == rights(tmp_path / "plain")
    f.chmod(0o600)
    want = rights(f)
    write_atomic(f, "[]")
    assert rights(f) == want and f.read_text() == "[]" and len(list(tmp_path.glob("*a.json*"))) == 1


@pytest.mark.skipif(os.name == "nt", reason="rights of this kind are only on macOS and Linux")
def test_a_settings_file_from_before_gets_its_photos_rights(tmp_path):
    photo, f = tmp_path / "a.raf", tmp_path / "a.raf.rdv"
    for p in (photo, f):
        p.write_text("")
    photo.chmod(0o644)
    f.chmod(0o600)
    write_atomic(f, "{}", like=photo)
    assert f.stat().st_mode & 0o044
    for p in (photo, f):
        p.chmod(0o600)  # both on purpose
    write_atomic(f, "[]", like=photo)
    assert not f.stat().st_mode & 0o077
