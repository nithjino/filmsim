"""One test per error and per warning in brief §4.9."""

from __future__ import annotations

import copy

import pytest

from conftest import child
from filmsim.presets.library import Library, load_file, new_entry
from filmsim.presets.paths import Ident
from filmsim.presets.search_paths import SearchRoot
from filmsim.presets.session import resolve_session


def issues(lib, pid, sev=None):
    out = lib.resolve(pid).issues
    return [i for i in out if sev is None or i.severity == sev]


def errors(lib, pid):
    return issues(lib, pid, "error")


def warnings(lib, pid):
    return issues(lib, pid, "warning")


# ---------------------------------------------------------------- errors


def test_structural_type_error_has_path(make_lib, colour_neg):
    bad = copy.deepcopy(colour_neg)
    bad["layers"][2]["grain"]["populations"][0]["per_um2"] = "lots"
    lib = make_lib(bad)
    errs = errors(lib, "generic-colour-neg-400")
    assert any(i.path == "$.layers[2].grain.populations[0].per_um2" for i in errs)
    assert any(i.idpath == ("layers", Ident("green"), "grain", "populations", Ident("fast"), "per_um2") for i in errs)


def test_structural_error_in_child_file(make_lib, colour_neg):
    lib = make_lib(colour_neg, child("c", "generic-colour-neg-400", box_iso="fast"))
    errs = errors(lib, "c")
    assert any(i.path == "$.box_iso" and i.scope == "file" for i in errs)


def test_unknown_field_is_error(make_lib, colour_neg):
    lib = make_lib(colour_neg, child("c", "generic-colour-neg-400", colour="red"))
    assert any(i.path == "$.colour" for i in errors(lib, "c"))


def test_duplicate_layer_id(make_lib, colour_neg):
    bad = copy.deepcopy(colour_neg)
    bad["layers"].append(copy.deepcopy(bad["layers"][0]))
    lib = make_lib(bad)
    assert any("duplicate layer id 'blue'" in i.message for i in errors(lib, bad["id"]))


def test_duplicate_population_id(make_lib, colour_neg):
    bad = copy.deepcopy(colour_neg)
    pops = bad["layers"][0]["grain"]["populations"]
    pops.append(copy.deepcopy(pops[0]))
    lib = make_lib(bad)
    assert any("duplicate population id 'fast'" in i.message for i in errors(lib, bad["id"]))


def test_duplicate_preset_id_in_same_root(tmp_path, colour_neg):
    import json

    d = tmp_path / "stocks"
    d.mkdir()
    (d / "a.json").write_text(json.dumps(colour_neg), encoding="utf-8")
    (d / "b.json").write_text(json.dumps(colour_neg), encoding="utf-8")
    lib = Library([SearchRoot(tmp_path, False)])
    assert any(any("duplicate id" in i.message for i in b.load_issues) for b in lib.broken)


def test_no_emulsion_layer(make_lib, colour_neg):
    bad = copy.deepcopy(colour_neg)
    bad["layers"] = [lay for lay in bad["layers"] if lay["role"] != "emulsion"]
    bad["couplers"]["dir"] = []
    lib = make_lib(bad)
    assert any(i.message == "stock has no emulsion layer" for i in errors(lib, bad["id"]))


def test_sampled_curve_length_mismatch(make_lib, colour_neg):
    lib = make_lib(colour_neg, child("c", "generic-colour-neg-400", layers=[{
        "id": "red", "sensitivity": {"sensitised": {"model": "sampled", "start_nm": 380, "step_nm": 5, "values": [0.0, 0.5, 1.0]}}}]))
    errs = errors(lib, "c")
    assert any("sampled curve has 3 values" in i.message
               and i.idpath == ("layers", Ident("red"), "sensitivity", "sensitised", "values") for i in errs)


def test_sampled_curve_full_grid_ok(make_lib, colour_neg):
    lib = make_lib(colour_neg, child("c", "generic-colour-neg-400", layers=[{
        "id": "red", "sensitivity": {"sensitised": {"model": "sampled", "start_nm": 380, "step_nm": 5, "values": [0.1] * 81}}}]))
    assert not errors(lib, "c")


def test_target_points_must_increase(make_lib, colour_neg):
    lib = make_lib(colour_neg, child("c", "generic-colour-neg-400", layers=[{
        "id": "red", "response": {"mode": "target", "points": [[-2, 0.2], [-1, 1.0], [-1.5, 1.5]]}}]))
    assert any("increase in log H" in i.message for i in errors(lib, "c"))


def test_unknown_inherits(make_lib):
    lib = make_lib(child("c", "does-not-exist"))
    assert any("unknown preset 'does-not-exist'" in i.message for i in errors(lib, "c"))


def test_unknown_session_references():
    lib = Library()
    e = load_file(lib.get("session-example").path)
    e.data["film"]["stock"] = "nope"
    e.data["output"] = "c41-standard"  # wrong type
    lib.entries[e.id] = e
    msgs = [i.message for i in resolve_session(lib, e.id).issues if i.is_error]
    assert any("unknown stock preset 'nope'" in m for m in msgs)
    assert any("is a development, not a output" in m for m in msgs)


def test_unknown_coupler_layer(make_lib, colour_neg):
    lib = make_lib(colour_neg, child("c", "generic-colour-neg-400",
                                     couplers={"dir": [{"from": "green", "to": "purple", "strength": 0.1, "spread_um": 5}]}))
    assert any("unknown layer id 'purple'" in i.message for i in errors(lib, "c"))


def test_unknown_layer_in_development_overrides():
    lib = Library()
    e = load_file(lib.get("session-example").path)
    e.data["overrides"]["development"] = {"layer_overrides": {"purple": {"contrast_scale": 1.1}}}
    lib.entries[e.id] = e
    msgs = [i.message for i in resolve_session(lib, e.id).issues if i.is_error]
    assert any("layer override for 'purple'" in m for m in msgs)


def test_bad_layer_order(make_lib, colour_neg):
    lib = make_lib(colour_neg, child("c", "generic-colour-neg-400", layer_order=["red"]))
    assert any(i.idpath == ("layer_order",) for i in errors(lib, "c"))


def test_inheritance_cycle(make_lib):
    lib = make_lib(child("a", "b", t="output"), child("b", "a", t="output"))
    assert any("cycle" in i.message for i in errors(lib, "a"))


def test_type_mismatch_in_inherits(make_lib, colour_neg):
    lib = make_lib(colour_neg, child("o", "generic-colour-neg-400", t="output"))
    assert any("of type 'stock', expected 'output'" in i.message for i in errors(lib, "o"))


def test_output_mode_mismatch():
    lib = Library()
    e = load_file(lib.get("scan-neutral").path)
    e.data["mode"] = "print"
    lib.entries[e.id] = e
    assert any("mode 'print' needs print set" in i.message for i in errors(lib, e.id))


def test_print_needs_paper_stock():
    lib = Library()
    e = load_file(lib.get("print-ra4-neutral").path)
    e.data["print"]["paper_stock"] = "generic-colour-neg-400"
    lib.entries[e.id] = e
    assert any("is not a paper stock" in i.message for i in errors(lib, e.id))


# ---------------------------------------------------------------- warnings


def test_blue_exposure_warning_when_filter_removed():
    lib = Library()
    assert not warnings(lib, "generic-colour-neg-400")
    w = warnings(lib, "impossible-no-yellow-filter")
    assert {i.idpath for i in w} == {
        ("layers", Ident("green"), "sensitivity", "native_blue"),
        ("layers", Ident("red"), "sensitivity", "native_blue"),
    }
    assert all("blue light will also expose this layer" in i.message for i in w)
    assert not errors(lib, "impossible-no-yellow-filter")


def test_blue_warning_from_stack_order(make_lib, colour_neg):
    # moving the filter below green exposes green to blue
    lib = make_lib(colour_neg, child("c", "generic-colour-neg-400",
                                     layer_order=["blue", "green", "yellow_filter", "red"]))
    w = warnings(lib, "c")
    assert [i.idpath[1] for i in w] == [Ident("green")]


def test_missing_dye_warning(make_lib, colour_neg):
    lib = make_lib(colour_neg, child("c", "generic-colour-neg-400",
                                     layers=[{"id": "red", "dye": {"forms": "magenta"}}]))
    assert any("no layer forming cyan dye" in i.message for i in warnings(lib, "c"))


def test_hits_to_develop_below_one_warning(make_lib, colour_neg):
    lib = make_lib(colour_neg, child("c", "generic-colour-neg-400", layers=[{
        "id": "red", "grain": {"populations": [{"id": "fast", "hits_to_develop": 0}]}}]))
    w = warnings(lib, "c")
    assert any(i.idpath[-1] == "hits_to_develop" for i in w)
    assert not errors(lib, "c")


def test_extreme_log_sigma_warning(make_lib, colour_neg):
    lib = make_lib(colour_neg, child("c", "generic-colour-neg-400", layers=[{
        "id": "red", "grain": {"populations": [{"id": "slow", "log_sigma": 1.8}]}}]))
    assert any("log_sigma 1.8 is extreme" in i.message for i in warnings(lib, "c"))


def test_shadowed_builtin_warning(tmp_path, colour_neg):
    import json

    from filmsim.presets.search_paths import default_roots

    user = default_roots()[1].path / "stocks"
    user.mkdir(parents=True)
    (user / "generic-colour-neg-400.json").write_text(json.dumps(colour_neg), encoding="utf-8")
    lib = Library()
    e = lib.get("generic-colour-neg-400")
    assert not e.builtin and e.shadows is not None and e.shadows.builtin
    assert any("replaces built-in" in i.message for i in warnings(lib, e.id))


def test_file_curve_found_and_missing(make_lib, colour_neg):
    lib = Library()
    assert not errors(lib, "generic-ra4-paper")
    lib2 = make_lib(colour_neg, child("c", "generic-colour-neg-400", layers=[{
        "id": "red", "dye": {"spectral_density": {"model": "file", "path": "curves/nope.csv", "column": "x"}}}]))
    assert any("not found" in i.message for i in errors(lib2, "c"))


@pytest.mark.parametrize("text", [
    '{"schema_version": 1, "type": "stock", "id": "x", "name": "für"}'.encode("latin-1"),
    b'{"schema_version": 1, "type": "stock", "id": "x", "name": "x", "box_iso": NaN}',
    b'{"schema_version": 1, "type": [1], "id": "x", "name": "x"}',
    b"[" * 100_000,
])
def test_a_file_that_is_no_preset_is_listed_as_broken(text):
    f = Library().user_root.path / "stocks" / "x.json"
    f.parent.mkdir(parents=True)
    f.write_bytes(text)
    lib = Library()
    assert [e.path for e in lib.broken] == [f] and lib.get("x") is None
    with pytest.raises(FileExistsError):  # its id looks free
        lib.save(new_entry(child("x", "gold-200-style")))
    assert f.read_bytes() == text


@pytest.mark.parametrize("body", [{"layers": -5}, {"layers": [1, 2]}, {"layers": [{"id": [1], "role": "emulsion"}]},
                                  {"couplers": {"dir": [{"from": [1], "to": {}}]}}])
def test_values_of_the_wrong_kind_are_errors_of_that_preset(make_lib, body):
    res = make_lib(child("x", "gold-200-style", **body), with_builtins=True).resolve("x")
    assert not res.ok and any(i.is_error for i in res.issues)


def test_numbers_that_are_none(make_lib, colour_neg):
    lib = make_lib(colour_neg)
    lib.get(colour_neg["id"]).data["layers"][0]["response"] = {"mode": "target", "points": [[-4, 0.1], [-2, float("nan")], [0, 2.0]]}
    r = lib.resolve(colour_neg["id"])
    assert r.model is None and any("finite" in i.message for i in r.issues)


def test_curve_file_outside_the_presets_folder(make_lib, colour_neg, tmp_path):
    f = tmp_path / "elsewhere.csv"
    f.write_text("nm,value\n380,0\n550,1\n780,0\n")
    layer = next(lay for lay in colour_neg["layers"] if lay["role"] == "emulsion")
    layer["sensitivity"]["sensitised"] = {"model": "file", "path": str(f), "column": "value"}
    r = make_lib(colour_neg).resolve(colour_neg["id"])
    assert r.model is not None and any("only works on this computer" in i.message for i in r.issues)
