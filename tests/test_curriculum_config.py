"""配置、30 天课表、打包路径解析与课表展示文本测试。"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

from tasks.event.curriculum import config as C
from tasks.event.curriculum.tool_ui import format_plan_text


def test_plan_has_30_days_and_expected_exams():
    plan = C.CurriculumPlan.load()
    assert plan.sorted_days() == list(range(1, 31))
    assert [d for d in plan.sorted_days() if plan.is_exam(d)] == [6, 12, 18, 24]
    assert plan.expected(1) == ["李箱", "李箱", "李箱"]
    assert plan.expected(30) == ["希斯克利夫", "浮士德", "以实玛利"]
    # 第 25 天槽 1 为游戏自动预填 ZZZ，手动槽仅 2/3
    assert plan.preset_slots(25) == [1]
    assert plan.manual_slots(25) == [(2, "浮士德"), (3, "希斯克利夫")]


def test_all_manual_teachers_have_grid_coordinates():
    plan = C.CurriculumPlan.load()
    for day in plan.sorted_days():
        for _slot, name in plan.manual_slots(day):
            assert C.teacher_point(name) is not None, f"第{day}天老师缺少坐标: {name}"


def test_scale_point_and_roi():
    assert C.scale_point((1920, 1080), (1600, 900)) == (1600, 900)
    assert C.scale_point((960, 540), (1280, 720)) == (640, 360)
    assert C.scale_roi((100, 200, 300, 400), (960, 540)) == (50, 100, 150, 200)


def test_frozen_onedir_resolves_assets_next_to_exe(tmp_path, monkeypatch):
    dist_dir = tmp_path / "AALC"
    internal_dir = dist_dir / "_internal"
    cur_assets = dist_dir / "assets" / "curriculum"
    cur_assets.mkdir(parents=True)
    internal_dir.mkdir(parents=True)

    repo_cur = Path(__file__).resolve().parents[1] / "assets" / "curriculum"
    shutil.copy(repo_cur / "curriculum_plan.yaml", cur_assets / "curriculum_plan.yaml")
    shutil.copy(repo_cur / "course_names.yaml", cur_assets / "course_names.yaml")
    fake_exe = dist_dir / "AALC.exe"
    fake_exe.write_bytes(b"")

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(fake_exe))
    monkeypatch.setattr(sys, "_MEIPASS", str(internal_dir), raising=False)

    C.clear_caches()
    try:
        assert C.resolve_assets_dir() == dist_dir / "assets"
        assert len(C.CurriculumPlan.load().days) == 30
        kws = C.load_course_keywords()
        assert "李箱" in kws and "醉手夜客" in kws
    finally:
        C.clear_caches()


def test_format_plan_text_no_brackets_and_battle_course():
    text = format_plan_text(C.CurriculumPlan.load())
    lines = [ln for ln in text.splitlines() if ln.strip()]
    assert len(lines) == 30
    assert all(ch not in text for ch in ("(", ")", "（", "）"))
    assert "期中考试" not in text
    assert "第  1 天：李箱、李箱、李箱" in text
    assert "第  6 天：战斗课程" in text
    assert "第 18 天：战斗课程" in text
    assert "第 25 天：ZZZ、浮士德、希斯克利夫" in text
