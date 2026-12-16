"""Regression tests for approved reference handoff and partial reruns."""

import asyncio
import hashlib
import json
from pathlib import Path

import pytest
from PIL import Image

from core.manifest_store import _atomic_write
from orchestrator.cli import main
from orchestrator.runner import Options, make_plan, run
from orchestrator.workflow import bind
from test_phase2_core import cfg, grade
from test_phase3a_workflows import BASE, CHAR, SCENE, graph_of, plan_for


class LocalStub:
    def __init__(self, scores=(), stop_after_head=False):
        self.scores = iter(scores)
        self.requests = []
        self.stop_after_head = stop_after_head

    async def generate(self, request):
        if self.stop_after_head and request.reference:
            raise asyncio.CancelledError()
        self.requests.append(request)
        graph = bind(request, "uploaded.png" if request.reference else None)
        assert graph["6"]["inputs"]["width"] == request.width
        assert graph["6"]["inputs"]["height"] == request.height
        if request.reference:
            assert graph["10"]["inputs"]["image"] == "uploaded.png"
        else:
            assert "10" not in graph
        return Image.new("RGB", (request.width, request.height), (100, len(self.requests), 20))

    async def score(self, image, prompt):
        return json.dumps(grade(next(self.scores, 95)))


@pytest.mark.parametrize("path,count", [(CHAR, 6), (SCENE, 4)])
def test_approved_bytes_routed_to_all_derivatives(tmp_path, path, count):
    plan = plan_for(path, Options(width=192, height=128, qc="local_vlm"))
    fake = LocalStub([83, 94])
    rows = asyncio.run(run(plan, tmp_path, "trial", fake, fake, keep_attempts=True))
    assert len(rows) == count and len(fake.requests) == count + 1
    head = rows[plan.jobs[0].asset_id]
    assert head["attempts"] == 2 and head["provenance"]["workflow"] == BASE.name
    root = tmp_path / "trial"
    parent = (root / head["selected_file"]).read_bytes()
    assert all(r.reference is None and r.workflow is plan.graph for r in fake.requests[:2])
    assert all(r.reference == parent and r.workflow is plan.ref_graph for r in fake.requests[2:])
    evidence = list((root / "attempts").rglob("*.json"))
    assert len(evidence) == count + 1
    for p in evidence:
        record = json.loads(p.read_text("utf8"))
        assert p.with_suffix(".png").exists()
        if record["reference_id"]:
            assert record["reference_id"] == head["asset_id"]
            assert record["reference_sha256"] == hashlib.sha256(parent).hexdigest()
            assert record["provenance"]["workflow"] == path.name
        else:
            assert record["passed"] == (record["attempt"] == 2)
    assert not plan.gaps(tmp_path, "trial")


def test_rejected_source_blocks_children_even_after_restart(tmp_path):
    plan = plan_for(CHAR, Options(size=128, qc="local_vlm", max_attempts=2))
    fake = LocalStub([82, 84])
    log = []
    for _ in range(2):
        rows = asyncio.run(run(plan, tmp_path, "trial", fake, fake, log=log.append))
        assert len(rows) == 1 and rows[plan.jobs[0].asset_id]["status"] == "needs_review"
        assert len(fake.requests) == 2
    assert sum(line.startswith("BLOCKED") for line in log) == 10


def test_resume_and_dependency_proofs_without_png_history(tmp_path):
    plan = plan_for(SCENE, Options(width=192, height=128))
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(run(plan, tmp_path, "trial", LocalStub(stop_after_head=True)))
    fake = LocalStub()
    rows = asyncio.run(run(plan, tmp_path, "trial", fake))
    assert len(fake.requests) == 3 and all(r.reference for r in fake.requests)
    assert not plan.gaps(tmp_path, "trial")
    root = tmp_path / "trial"
    assert not list((root / "attempts").rglob("*.png"))
    next((root / "attempts").rglob("01.json")).write_text("broken", encoding="utf8")
    assert list(plan.gaps(tmp_path, "trial").values()) == ["reference_changed"]
    asyncio.run(run(plan, tmp_path, "trial", fake))
    assert len(fake.requests) == 4 and not plan.gaps(tmp_path, "trial")
    (root / rows[plan.jobs[0].asset_id]["selected_file"]).unlink()
    gaps = plan.gaps(tmp_path, "trial")
    assert len(gaps) == 4 and list(gaps.values()).count("reference_unavailable") == 3
    asyncio.run(run(plan, tmp_path, "trial", fake))
    assert len(fake.requests) == 8 and not plan.gaps(tmp_path, "trial")


def test_only_dependent_graph_changes_trigger_rerun(tmp_path):
    before = plan_for(CHAR)
    graph = graph_of(CHAR)
    graph["7"]["inputs"]["steps"] += 1
    ref = tmp_path / "alternate.json"
    _atomic_write(ref, json.dumps(graph).encode())
    after = make_plan(Path("examples/characters.csv"), BASE, cfg(), Options(), limit=1, ref_workflow=ref)
    assert [a.signature == b.signature for a, b in zip(before.jobs, after.jobs)] == [True] + [False]*5
    config = cfg()
    config["art_notes"]["CHAR_MIRA_001"] = "A different cloak"
    changed = plan_for(CHAR, config=config)
    assert all(a.signature != b.signature for a, b in zip(before.jobs, changed.jobs))


def test_cli_end_to_end_local_transport_stub(tmp_path, monkeypatch, capsys):
    from orchestrator.backends.comfyui_backend import ComfyUIBackend
    fake = LocalStub()
    monkeypatch.setattr(ComfyUIBackend, "generate", fake.generate)
    monkeypatch.setattr(ComfyUIBackend, "score", fake.score)
    flags = ["--csv", "examples/scenes.csv", "--location-group", "FOG_QUAY", "--workflow", str(BASE),
             "--ref-workflow", str(SCENE), "--width", "256", "--height", "144",
             "--qc", "local_vlm", "--keep-attempts", "--out", str(tmp_path)]
    assert main(["run", *flags]) == 0
    assert len(fake.requests) == 4 and fake.requests[-1].height == 144
    capsys.readouterr()
    assert main(["scan", *flags]) == 0
    assert json.loads(capsys.readouterr().out)["pending"] == {}


@pytest.mark.parametrize("group", ["REED_KILN", "REED_WORKSHOP"])
def test_workshop_night_and_non_mira_character_are_generic(tmp_path, group):
    scenes = tmp_path / "scenes.csv"
    scenes.write_text(Path("examples/scenes.csv").read_text("utf8").replace("REED_KILN", group),
                      encoding="utf8")
    plan = make_plan(scenes, BASE, cfg(), Options(), location_group=group, ref_workflow=SCENE)
    assert len(plan.jobs) == 4 and "窑火" in plan.jobs[-1].prompt
    assert all(word not in plan.jobs[-1].prompt.lower()
               for word in ("harbour", "pier", "tower", "silvery water", "elevated camera"))
    rows = Path("examples/characters.csv").read_text("utf8").splitlines()
    people = tmp_path / "people.csv"
    people.write_text(rows[0] + "\n" + rows[2].replace(",SR,", ",SSR,") + "\n", encoding="utf8")
    jobs = make_plan(people, BASE, cfg(), Options(), ref_workflow=CHAR).jobs
    assert len(jobs) == 6 and "风雨油布衣" in jobs[4].prompt
    assert all(term not in job.prompt.lower() for job in jobs for term in
               ("mira", "moon embroidery", "navy tunic", " her ", "auburn", "twin white sail"))


def test_art_notes_merge_by_asset_then_step_and_never_repeat_a_scene_key():
    baseline = plan_for(CHAR)
    config = cfg()
    key = "CHAR_MIRA_001__contact_sheet"
    config["art_notes"][key] = "Keeper-specific detail"
    changed = plan_for(CHAR, config=config)
    assert [a.asset_id for a, b in zip(baseline.jobs, changed.jobs) if a.signature != b.signature] == [key]
    text = changed.jobs[-1].prompt
    assert text.index("Mira, adult") < text.index("Keeper-specific detail")
    assert "moon embroidery" in baseline.jobs[4].prompt and "navy tunic" in baseline.jobs[-1].prompt
    assert plan_for(SCENE).jobs[-1].prompt.count("Relight the harbour") == 1


def test_selected_second_round_uses_new_parent_proof(tmp_path):
    plan = plan_for(SCENE, Options(size=128, qc="local_vlm", max_attempts=2))
    fake = LocalStub([95, 70, 96])
    rows = asyncio.run(run(plan, tmp_path, "trial", fake, fake))
    child = plan.jobs[1]
    assert rows[child.asset_id]["attempts"] == 2 and rows[child.asset_id]["status"] == "completed"
    path = tmp_path / "trial" / "attempts" / child.asset_id / child.signature
    old, selected = path / "01.json", path / "02.json"
    def stale(file):
        data = json.loads(file.read_text("utf8"))
        data["reference_sha256"] = "0" * 64
        _atomic_write(file, json.dumps(data).encode())
    original = old.read_bytes()
    stale(old)
    assert not plan.gaps(tmp_path, "trial")
    _atomic_write(old, original)
    stale(selected)
    assert plan.gaps(tmp_path, "trial") == {child.asset_id: "reference_changed"}


def test_exhausted_plan_checks_the_earlier_high_score(tmp_path):
    plan = plan_for(SCENE, Options(size=128, qc="local_vlm", max_attempts=3))
    fake = LocalStub([95, 65, 83, 70])
    rows = asyncio.run(run(plan, tmp_path, "trial", fake, fake))
    child = plan.jobs[1]
    assert rows[child.asset_id]["vlm_qc"]["score"] == 83
    path = tmp_path / "trial" / "attempts" / child.asset_id / child.signature
    (path / "03.json").unlink()
    assert plan.gaps(tmp_path, "trial") == {child.asset_id: "unfinished"}
    (path / "02.json").unlink()
    assert plan.gaps(tmp_path, "trial") == {child.asset_id: "reference_changed"}
