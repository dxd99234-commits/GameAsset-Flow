import asyncio
import json
from pathlib import Path

import pytest

from orchestrator.runner import Options, make_plan, run
from orchestrator.cli import DEFAULT_GRAPH, main
from test_phase2_core import cfg, grade, icon


class Fake:
    def __init__(self, grades=(), cancel=None):
        self.grades = iter(grades)
        self.seeds = []
        self.cancel = cancel

    async def generate(self, request):
        self.seeds.append(request.seed)
        if self.cancel == len(self.seeds):
            raise asyncio.CancelledError()
        image = icon()
        image.putpixel((127, 127), (len(self.seeds)*10, 20, 30, 255))
        return image

    async def score(self, image, prompt):
        assert "artifact_cleanliness" in prompt
        return next(self.grades)


def planned(n=1, **options):
    return make_plan(Path("examples/props.csv"), DEFAULT_GRAPH, cfg(), Options(**options), n)


def test_keep_best_after_five_and_no_sixth_attempt(tmp_path):
    fake = Fake([json.dumps(grade(72)), json.dumps(grade(99, passed=False)), "broken",
                 json.dumps(grade(80)), json.dumps(grade(91, hard_failures=["cut"]))])
    plan = planned(qc="local_vlm")
    item = asyncio.run(run(plan, tmp_path, "trial", fake, fake))["PROP_BELL_001"]
    assert item["attempts"] == 5 and item["vlm_qc"]["score"] == 99
    assert item["status"] == "needs_review" and item["provenance"]["seed"] == fake.seeds[1]
    assert len(set(fake.seeds)) == 5
    assert plan.gaps(tmp_path, "trial") == {"PROP_BELL_001": "unfinished"}
    asyncio.run(run(plan, tmp_path, "trial", fake, fake))
    assert len(fake.seeds) == 5


def test_passing_candidate_outranks_higher_vetoed_score(tmp_path):
    fake = Fake([json.dumps(grade(98, hard_failures=["wrong"])), json.dumps(grade(86))])
    result = asyncio.run(run(planned(qc="local_vlm"), tmp_path, "trial", fake, fake))
    row = next(iter(result.values()))
    assert row["attempts"] == 2 and row["status"] == "completed"
    assert row["vlm_qc"]["score"] == 86 and row["provenance"]["seed"] == fake.seeds[1]


def test_cancel_and_resume_at_asset_boundary(tmp_path):
    plan = planned(3)
    fake = Fake(cancel=2)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(run(plan, tmp_path, "run", fake))
    assert len(plan.gaps(tmp_path, "run")) == 2
    fresh = Fake()
    rows = asyncio.run(run(plan, tmp_path, "run", fresh))
    assert len(rows) == 3 and len(fresh.seeds) == 2 and not plan.gaps(tmp_path, "run")
    assert fresh.seeds[0] == fake.seeds[1]
    asyncio.run(run(plan, tmp_path, "run", fresh))
    assert len(fresh.seeds) == 2


def test_mid_step_cancel_preserves_best_and_budget(tmp_path):
    plan = planned(qc="local_vlm")
    fake = Fake([json.dumps(grade(84))], cancel=2)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(run(plan, tmp_path, "run", fake, fake))
    next_fake = Fake(["bad"] * 4)
    item = asyncio.run(run(plan, tmp_path, "run", next_fake, next_fake))["PROP_BELL_001"]
    assert len(next_fake.seeds) == 4 and item["attempts"] == 5
    assert item["vlm_qc"]["score"] == 84


def test_raw_is_not_final_and_tamper_is_detected(tmp_path):
    plan = planned(stage="generate")
    fake = Fake()
    item = asyncio.run(run(plan, tmp_path, "run", fake))["PROP_BELL_001"]
    assert not plan.gaps(tmp_path, "run") and planned().gaps(tmp_path, "run")
    assert item["status"] == "needs_review"
    (tmp_path / "run" / item["selected_file"]).write_bytes(b"not an image")
    assert plan.gaps(tmp_path, "run")
    asyncio.run(run(plan, tmp_path, "run", fake))
    assert len(fake.seeds) == 2 and not plan.gaps(tmp_path, "run")


def test_cli_run_offline(tmp_path, monkeypatch):
    from orchestrator.backends.comfyui_backend import ComfyUIBackend
    monkeypatch.setattr(ComfyUIBackend, "generate", Fake().generate)
    monkeypatch.setattr(ComfyUIBackend, "score", Fake([json.dumps(grade())]).score)
    command = ["run", "--csv", "examples/props.csv", "--limit", "1",
               "--out", str(tmp_path), "--qc", "local_vlm"]
    assert main(command) == main(command) == 0
    assert json.loads((tmp_path / "default/manifest.json").read_text("utf8"))["items"][0]["status"] == "completed"
