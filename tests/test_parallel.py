"""Work shared out over threads gives what one thread gives, only sooner."""

from __future__ import annotations

import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest

import test_tiles
from filmsim import fast, parallel
from filmsim.presets.library import Library
from filmsim.render import physical, tiles
from filmsim.render.interface import Cancelled, CancelToken, Rect
from filmsim.schema.models import Tone
from filmsim.sim import dye
from filmsim.sim.denoise import denoise
from filmsim.sim.highlights import reconstruct
from filmsim.sim.pipeline import prepare
from filmsim.sim.tone import apply_tone
from test_tiles import picture, session


@pytest.fixture(scope="module")
def lib():
    return Library()


@pytest.fixture
def threads(monkeypatch):
    monkeypatch.setattr(parallel, "workers", lambda: 4)
    monkeypatch.setattr(parallel, "SMALL", 1)
    monkeypatch.setattr(tiles, "WHOLE_PX", 1)
    monkeypatch.setattr(tiles, "TILE_PX", 100)


def render(lib, rs, image=None, cancel=None, roi=None):
    return physical.PhysicalRenderer(lib.curve_roots).render(rs, image or picture(), roi, 1.0, cancel or CancelToken()).data


@pytest.mark.parametrize("stock,dev,output,optics", [
    ("portra-400-style", "c41-standard", "scan-neutral", True), ("provia-100f-style", "e6-standard", "scan-neutral", False),
    ("portra-400-style", "c41-standard", "print-ra4-neutral", False), ("tri-x-400-style", "d76-standard", "print-bw-multigrade", False),
])
def test_threads_give_the_same_picture(lib, monkeypatch, threads, stock, dev, output, optics):
    rs = session(lib, stock, dev, output, optics=optics)
    many = render(lib, rs)
    monkeypatch.setattr(parallel, "workers", lambda: 1)
    one = render(lib, rs)
    assert np.array_equal(many, one)


def test_work_is_really_shared(threads):
    seen, all_there = set(), threading.Barrier(4, timeout=10)

    def one(_):
        seen.add(threading.get_ident())
        all_there.wait()  # fails unless four run at once

    parallel.each(one, range(4))
    assert len(seen) == 4 and threading.get_ident() not in seen
    assert parallel.each(lambda i: parallel.each(lambda j: i * j, range(3)), range(6))[5] == [0, 5, 10]  # inside each other


def test_an_error_stops_the_rest_and_comes_out(threads):
    started = []

    def one(i):
        started.append(i)
        time.sleep(0.01)
        if i == 0:
            raise ValueError("first")

    with pytest.raises(ValueError, match="first"):
        parallel.each(one, range(400))
    n = len(started)
    time.sleep(0.05)
    assert len(started) == n < 400


def test_cancelling_a_threaded_render(lib, threads):
    class Late(CancelToken):
        left = 6

        def check(self):
            self.left -= 1
            if self.left <= 0:
                raise Cancelled

    rs = session(lib, "portra-400-style", "c41-standard", "scan-neutral")
    with pytest.raises(Cancelled):
        render(lib, rs, cancel=Late())


def test_the_steps_before_the_film_are_the_same_on_any_number_of_threads(monkeypatch, threads):
    y, x = np.mgrid[0:91, 0:120].astype(np.float32)
    light = 0.3 + 2.0 * np.exp(-((x - 60) ** 2 + (y - 40) ** 2) / 300)
    noise = np.random.default_rng(1).normal(0, 0.02, (91, 120, 3))
    img = np.minimum(light[..., None] * np.array([0.8, 1.0, 0.7]) + noise, 1.0).clip(0).astype(np.float32)
    steps = {
        "denoise": lambda: denoise(img, 0.7),
        "tone": lambda: apply_tone(img, Tone(contrast=1.3, gamma=0.9, highlights=2, shadows=-1), 0.5),
        "inpaint": lambda: reconstruct(img, (1, 1, 1), "inpaint"),
        "extend": lambda: reconstruct(img, (1, 1, 1), "extend"),
    }
    many = {k: f() for k, f in steps.items()}
    monkeypatch.setattr(parallel, "workers", lambda: 1)
    monkeypatch.setattr(parallel, "SMALL", 1 << 30)  # in one piece
    for k, f in steps.items():
        assert np.array_equal(many[k], f()), k
        assert not np.array_equal(many[k], img), k


def test_fourier_transforms(threads):
    a = np.random.default_rng(1).random((90, 121), np.float32)
    spec = parallel.rfft2(a)
    assert np.array_equal(spec, np.fft.rfft2(a))
    assert np.allclose(parallel.irfft2(spec, 121), a, atol=1e-6)


@pytest.mark.parametrize("clouds", [True, False])
def test_dye_tables_match_the_direct_sum(lib, monkeypatch, clouds):
    fm = prepare(lib.resolve("portra-400-style").model, lib.resolve("c41-standard").model)
    layers = [m for m in fm.layers if m.is_dye]
    top = max(m.max_density for m in layers)
    q = [np.random.default_rng(i).uniform(0, 2.5 * top, 6000).astype(np.float32) for i in range(len(layers))]  # also beyond full development
    inside = [m.amount_in_cloud for m in layers] if clouds else None
    args = q, [m.spectra for m in layers], fm.fixed_density, inside
    table = dye.channel_transmittance(*args)
    monkeypatch.setattr(dye, "FEW", 10**9)
    assert np.allclose(table, dye.channel_transmittance(*args), rtol=1e-4, atol=1e-7)


def test_input_is_kept_until_it_changes(lib, monkeypatch):
    from filmsim.render import input_stage

    calls = []
    real = input_stage._film_input
    monkeypatch.setattr(input_stage, "_film_input", lambda *a: calls.append(1) or real(*a))
    img, rs = picture(), session(lib, "portra-400-style", "c41-standard", "scan-neutral")
    first = render(lib, rs, img)
    rs.session.render.seed += 1
    assert not np.array_equal(render(lib, rs, img), first) and len(calls) == 1
    rs.session.render.seed -= 1
    assert np.array_equal(render(lib, rs, img), first) and len(calls) == 1  # nothing wrote to it
    rs.session.input.exposure_offset_ev += 1.0
    brighter = render(lib, rs, img)
    assert len(calls) == 2 and brighter.mean() > first.mean()
    assert np.array_equal(brighter, render(lib, rs))  # a fresh image gives the same
    render(lib, rs, img, roi=Rect(0, 0, test_tiles.W // 2, test_tiles.H // 2))
    assert img.prepared[1].lin.shape[:2] == (test_tiles.H, test_tiles.W)


@pytest.mark.parametrize("film,dev,output", [("portra-400-style", "c41-standard", "scan-neutral"), ("portra-400-style", "c41-standard", "print-ra4-neutral"),
                                             ("tri-x-400-style", "d76-standard", "print-bw-multigrade")])
def test_developed_film_is_kept_while_only_the_output_changes(lib, monkeypatch, film, dev, output):
    calls = []
    real = physical.PhysicalRenderer._develop
    monkeypatch.setattr(physical.PhysicalRenderer, "_develop", lambda *a, **k: calls.append(1) or real(*a, **k))
    img, rs = picture(), session(lib, film, dev, output)
    first = render(lib, rs, img)

    def turn(by):
        if rs.output.mode == "print":
            rs.output.print.enlarger.exposure_stops += by
        else:
            rs.output.scan.channels.r.gamma += by

    turn(0.3)
    changed = render(lib, rs, img)
    assert len(calls) == 1 and not np.array_equal(changed, first)
    assert np.array_equal(changed, render(lib, rs))  # what a fresh image gives
    calls.clear()
    turn(-0.3)
    assert np.allclose(render(lib, rs, img), first, atol=1e-6) and not calls  # nothing wrote to it
    for change in (lambda: setattr(rs.session.render, "seed", 9), lambda: setattr(rs.session.input, "exposure_offset_ev", 1.0),
                   lambda: setattr(rs, "development", rs.development.model_copy(update={"time_scale": 1.3})),
                   lambda: setattr(rs.session.film.format, "width_mm", 20.0), lambda: setattr(rs, "stock", rs.stock.model_copy(update={"box_iso": 200}))):
        calls.clear()
        change()
        new = render(lib, rs, img)
        assert len(calls) == 1 and np.array_equal(new, render(lib, rs))


def test_numba_loops_in_two_threads_do_not_stop_the_program():
    code = """
import threading
import numpy as np
from filmsim import fast
x, xp = np.random.default_rng(0).random((256, 256), np.float32), np.linspace(0, 1, 9)
ts = [threading.Thread(target=lambda: [fast.interp(x, xp, xp) for _ in range(1500)]) for _ in range(3)]
[t.start() for t in ts]
[t.join() for t in ts]
"""
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)  # a crash would end the tests
    assert r.returncode == 0, r.stderr[-500:]


def test_nothing_waits_for_a_loop_that_takes_long(threads, monkeypatch):
    """Neither for numba's, where its scheduler can't run two at once, nor for the shared threads."""
    monkeypatch.setattr(parallel, "_numba_allows_threads", lambda: False)
    x, xp = np.linspace(0, 1, 1000, dtype=np.float32).reshape(10, 100), np.linspace(0, 1, 9)
    want, done = fast.interp(x, xp, xp), threading.Event()
    busy = threading.Thread(target=lambda: parallel.each(lambda _: done.wait(20), range(8), long=True))
    busy.start()
    with parallel._turn:
        assert np.allclose(fast.interp(x, xp, xp), want, atol=1e-6)
        assert parallel.each(lambda i: i, range(8)) == list(range(8)) and busy.is_alive()
    done.set()
    busy.join()


def test_every_numba_loop_can_run_beside_others():
    for p in Path(parallel.__file__).parent.rglob("*.py"):
        text = p.read_text(encoding="utf-8")
        assert "parallel=True" not in text or p.name == "parallel.py", p.name
        for m in re.finditer(r"^(@.*)\ndef (\w+)(.*\n(?:(?: .*|\).*)?\n)*)", text, re.M):
            assert "prange(" not in m[3] or m[1].startswith("@parallel.njit(") or m[2] == "_touch", f"{p.name}: {m[2]}"
