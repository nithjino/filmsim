from __future__ import annotations

from conftest import child
from filmsim.presets import stock_ops


def ids(res):
    return [lay["id"] for lay in res.data["layers"]]


def _child_env(make_lib, colour_neg):
    lib = make_lib(colour_neg, child("c", "generic-colour-neg-400"))
    return lib, lib.get("c").data, lib.resolve("generic-colour-neg-400").data


def test_child_add_move_delete_layers(make_lib, colour_neg):
    lib, local, parent = _child_env(make_lib, colour_neg)
    lid = stock_ops.add_layer(local, parent, lib.resolve("c").data, "interlayer", 1)
    assert ids(lib.resolve("c")) == ["blue", lid, "yellow_filter", "green", "red"]
    stock_ops.move_layer(local, parent, lib.resolve("c").data, "red", 0)
    assert ids(lib.resolve("c"))[0] == "red"
    stock_ops.delete_layer(local, parent, lib.resolve("c").data, "yellow_filter")
    r = lib.resolve("c")
    assert "yellow_filter" not in ids(r) and r.ok, [i.format() for i in r.issues]
    assert {"id": "yellow_filter", "remove": True} in local["layers"]


def test_child_delete_emulsion_removes_couplers(make_lib, colour_neg):
    lib, local, parent = _child_env(make_lib, colour_neg)
    stock_ops.delete_layer(local, parent, lib.resolve("c").data, "green")
    r = lib.resolve("c")
    assert all("green" not in (e["from"], e["to"]) for e in r.data["couplers"]["dir"])
    assert not [i for i in r.issues if i.is_error]


def test_root_ops(make_lib, colour_neg):
    lib = make_lib(colour_neg)
    local = lib.get("generic-colour-neg-400").data
    res = lambda: lib.resolve("generic-colour-neg-400")  # noqa: E731
    lid = stock_ops.duplicate_layer(local, None, res().data, "red")
    assert ids(res()) == ["blue", "yellow_filter", "green", "red", lid]
    stock_ops.move_layer(local, None, res().data, lid, 0)
    assert ids(res())[0] == lid and "layer_order" not in local
    stock_ops.delete_layer(local, None, res().data, lid)
    assert ids(res()) == ["blue", "yellow_filter", "green", "red"]


def test_couplers_and_populations_in_child(make_lib, colour_neg):
    lib, local, parent = _child_env(make_lib, colour_neg)
    stock_ops.set_coupler(local, parent, "red", "red", 0.2, 5)
    stock_ops.remove_coupler(local, parent, "green", "red")
    edges = {(e["from"], e["to"]) for e in lib.resolve("c").data["couplers"]["dir"]}
    assert ("red", "red") in edges and ("green", "red") not in edges
    pid = stock_ops.add_population(local, parent, lib.resolve("c").data, "red")
    stock_ops.remove_population(local, parent, "red", "slow")
    pops = [p["id"] for p in lib.resolve("c").data["layers"][3]["grain"]["populations"]]
    assert pops == ["fast", "medium", pid]
    assert lib.resolve("c").ok


def test_estimate_curve_monotonic():
    import numpy as np

    from filmsim.presets.library import Library
    from filmsim.render.estimate import estimate_curve

    lay = Library().resolve("generic-bw-pan-400").data["layers"][0]
    x, d = estimate_curve(lay)
    assert np.all(np.diff(d) >= -1e-9) and d[-1] > 2.0 and d[0] < 0.2
    narrow = {**lay, "grain": {**lay["grain"], "populations": [{**p, "log_sigma": 0.1} for p in lay["grain"]["populations"]]}}
    _, d2 = estimate_curve(narrow)
    assert np.max(np.diff(d2)) > np.max(np.diff(d))  # narrow spread → steeper


def test_coupler_that_runs_out_can_be_set_and_cleared(make_lib, colour_neg):
    local = {}
    stock_ops.set_coupler(local, None, "green", "red", 0.2, 30, 0.3)
    assert local["couplers"]["dir"][0]["runs_out_at"] == 0.3
    parent, child_data = local, {}
    stock_ops.set_coupler(child_data, parent, "green", "red", 0.2, 30, None)
    assert child_data["couplers"]["dir"][0]["runs_out_at"] is None  # said outright, or the parent's would come back
    stock_ops.set_coupler(plain := {}, None, "green", "red", 0.2, 30)
    assert "runs_out_at" not in plain["couplers"]["dir"][0]
