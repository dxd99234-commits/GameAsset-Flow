import json
import multiprocessing
import os
import stat
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw

from core import manifest_store as store
from core.quality_gate import CheckedAsset, check_image

RUN = "sample_001"
ID = "PROP_BELL_001"
SOURCE = {
    "backend": "comfyui_local", "workflow": "test_fixture", "base_model": "",
    "seed": 17, "loras": [{"name": "synthetic", "weight": 0.5}],
    "final_prompt": "一只陶铃", "duration_sec": 0.0,
}


def sample(color="#265563"):
    image = Image.new("RGBA", (256, 256))
    ImageDraw.Draw(image).ellipse((31, 33, 224, 222), fill=color)
    return CheckedAsset(image, check_image(image, 256))


def save(root, icon=None, **kwargs):
    values = dict(run_id=RUN, asset_id=ID, name="退潮铃", provenance=SOURCE)
    return store.export_asset(root, icon or sample(), **{**values, **kwargs})


def read(root):
    return json.loads((root / RUN / "manifest.json").read_text(encoding="utf-8"))


def test_png_metadata_manifest_and_thumbnails(tmp_path):
    item = save(tmp_path, final_prompt="原创图标")
    data = read(tmp_path)
    assert data == {"schema_version": "1.0", "run_id": RUN,
                    "style_profile": "fantasy_handpainted@v1", "items": [item]}
    assert item["selected_file"] == f"props/common/{ID}_v01.png"
    assert item["thumbnail_file"] == f"props/common/_thumb64/{ID}_64px.png"
    assert item["status"] == "completed" and item["attempts"] == 1
    assert item["rule_gate"] == sample().report
    assert item["vlm_qc"]["enabled"] is False and item["vlm_qc"]["score"] is None
    assert item["provenance"]["final_prompt"] == "原创图标"
    assert len(item["plan_signature"]) == 16
    for path, size in [(item["selected_file"], 256), (item["thumbnail_file"], 64),
                       (item["thumbnail_file"].replace("64", "128"), 128)]:
        file = tmp_path / RUN / path
        assert b"tEXtprovenance\x00" in file.read_bytes()
        with Image.open(file) as icon:
            icon.load()
            assert icon.mode == "RGBA" and icon.size == (size, size)
            assert json.loads(icon.info["provenance"]) == item["provenance"]
            for key in ("asset_id", "asset_type", "plan_signature"):
                assert icon.info[key] == item[key]
    assert not list(tmp_path.rglob("*.tmp"))


def test_failure_is_preserved_for_review(tmp_path):
    image = Image.new("RGB", (256, 256), "white")
    item = save(tmp_path, CheckedAsset(image, check_image(image, 256)),
                plan_signature="a1b2c3d4", provenance=None)
    assert item["status"] == "needs_review"
    assert "missing_alpha" in item["rule_gate"]["issues"]
    assert item["plan_signature"] == "a1b2c3d4"
    assert (tmp_path / RUN / item["selected_file"]).exists()


def test_unchanged_retry_does_not_write_and_repairs_missing_thumbnail(tmp_path, monkeypatch):
    original = save(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(store, "_atomic_write", lambda *_: pytest.fail("unexpected write"))
        assert save(tmp_path) == original
    thumb = tmp_path / RUN / original["thumbnail_file"]
    thumb.unlink()
    assert save(tmp_path) == original and thumb.is_file()
    assert read(tmp_path)["items"] == [original]


@pytest.mark.parametrize("change", ["pixels", "rarity", "prompt"])
def test_same_id_different_result_keeps_old_version(tmp_path, change):
    first = save(tmp_path)
    old = {f: f.read_bytes() for f in tmp_path.rglob("*.png")}
    options = {"pixels": {"icon": sample("red")}, "rarity": {"rarity": "epic"},
               "prompt": {"final_prompt": "蓝铃"}}[change]
    changed = save(tmp_path, **options)
    assert changed["selected_file"].endswith("_v02.png")
    assert changed == save(tmp_path, **options)
    assert read(tmp_path)["items"] == [changed]
    assert len(list(tmp_path.rglob("*.png"))) == 6
    assert all(f.read_bytes() == before for f, before in old.items())
    if change == "prompt":
        assert changed["plan_signature"] != first["plan_signature"]


@pytest.mark.parametrize("failure", ["png", "manifest", "flush"])
def test_interrupted_update_preserves_published_result(tmp_path, monkeypatch, failure):
    previous = save(tmp_path)
    before = {f: f.read_bytes() for f in (tmp_path / RUN).rglob("*") if f.is_file()}
    replace = os.replace

    def broken_replace(source, target):
        assert source.parent == target.parent and source.suffix == ".tmp"
        if target.suffix == (".json" if failure == "manifest" else ".png"):
            raise OSError("simulated interruption")
        replace(source, target)

    def broken_sync(fd):
        raise OSError("simulated interruption")

    with monkeypatch.context() as patch:
        patch.setattr(store.os, "replace", broken_replace)
        if failure == "flush":
            patch.setattr(store.os, "fsync", broken_sync)
        with pytest.raises(OSError, match="interruption"):
            save(tmp_path, sample("red"))
    assert not list(tmp_path.rglob("*.tmp"))
    assert all(f.read_bytes() == content for f, content in before.items())
    assert read(tmp_path)["items"] == [previous]
    new = save(tmp_path, sample("red"))
    assert new["selected_file"].endswith("_v02.png")
    assert read(tmp_path)["items"] == [new]


@pytest.mark.parametrize("bad", [
    {"run_id": "../escape"}, {"asset_id": r"..\escape"}, {"asset_id": "CON"},
    {"run_id": ""}, {"asset_id": "x" * 97}, {"rarity": "unknown"}, {"name": " "},
    {"asset_type": "other"}, {"style_profile": "unversioned"},
    {"provenance": {"extra": "no"}}, {"provenance": {"loras": ["no"]}},
    {"plan_signature": "invalid"}, {"provenance": {"duration_sec": float("nan")}},
])
def test_invalid_input_cannot_publish(tmp_path, bad):
    with pytest.raises(ValueError):
        save(tmp_path, **bad)
    assert not list(tmp_path.rglob("manifest.json"))


def test_incompatible_run_and_colliding_id(tmp_path):
    save(tmp_path)
    with pytest.raises(ValueError, match="mismatch"):
        save(tmp_path, style_profile="other@v2")
    with pytest.raises(ValueError, match="collision"):
        save(tmp_path, asset_id=ID.lower())
    assert len(read(tmp_path)["items"]) == 1


@pytest.mark.parametrize("mutation", ["duplicate", "traversal", "wrong_type", "filename"])
def test_refuse_to_overwrite_malformed_records(tmp_path, mutation):
    save(tmp_path)
    file = tmp_path / RUN / "manifest.json"
    data = read(tmp_path)
    if mutation == "duplicate":
        data["items"] *= 2
    elif mutation == "wrong_type":
        data["items"] = {}
    else:
        data["items"][0]["selected_file"] = "../escape_v01.png" if mutation == "traversal" else "?"
    payload = json.dumps(data).encode("utf8")
    store._atomic_write(file, payload)
    with pytest.raises(ValueError):
        save(tmp_path)
    assert file.read_bytes() == payload


@pytest.mark.parametrize("link,flags", [(stat.S_IFLNK, 0), (stat.S_IFDIR, stat.FILE_ATTRIBUTE_REPARSE_POINT)])
def test_reject_link_or_junction(tmp_path, monkeypatch, link, flags):
    fake = SimpleNamespace(st_mode=link, st_file_attributes=flags)
    with monkeypatch.context() as patch:
        patch.setattr(Path, "lstat", lambda self: fake)
        with pytest.raises(ValueError, match="reparse point"):
            store._inside(tmp_path, "props/common/file.png")


@pytest.mark.parametrize("relative", ["../escape", "/abs", "foo/../bar", r"..\escape", "x:stream"])
def test_path_components_are_confined(tmp_path, relative):
    with pytest.raises(ValueError, match="escapes"):
        store._inside(tmp_path, relative)


def test_new_folder_does_not_depend_on_windows_resolve_aliases(tmp_path, monkeypatch):
    # Simulate the two spellings observed for a new directory during parallel exports.
    folder = tmp_path / RUN
    original = Path.resolve

    def unstable(self, *args, **kwargs):
        if self.parent == folder and not folder.exists():
            return tmp_path / "alias" / RUN / self.name
        return original(self, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "resolve", unstable)
        assert store._inside(folder, "manifest.json") == folder / "manifest.json"


def _worker(root, i):
    return save(root, asset_id=f"PROP_BELL_{i % 6:03d}")["asset_id"]


@pytest.mark.parametrize("processes", [False, True])
def test_parallel_unique_and_repeated_assets(tmp_path, processes):
    pool = (ProcessPoolExecutor(2, mp_context=multiprocessing.get_context("spawn"))
            if processes else ThreadPoolExecutor(6))
    with pool:
        results = [pool.submit(_worker, tmp_path, i) for i in range(12)]
        ids = {result.result(timeout=60) for result in results}
    assert len(ids) == 6
    assert [item["asset_id"] for item in read(tmp_path)["items"]] == sorted(ids)
    assert len(list(tmp_path.rglob("*.png"))) == 18
    assert not list(tmp_path.rglob("*.tmp"))
