"""**导出计划的跨层断言**（T27 · 实施计划 **§11**）—— 两份导出常量**不许分叉**。

⚠️ **为什么要有这个文件**：导出的**产物清单 / 双版本尺寸 / 顺序**在仓库里有**两份**：

* **Python 侧** `services/pipeline/src/pipeline/export.py` = **真相源**
  （`tool_worker` 的产物登记与断点续跑判据都按它）；
* **前端侧** `tool-web/src/export/plan.ts` = **消费方**
  （导出页与驱动脚本按它出画面尺寸与文件名）。

→ 两份**各写各的**时：**谁也不知道对不上**（**不报错** —— 只是某个文件少一个 /
尺寸错一个 / 顺序反了 → 到发布那天才发现）
→ 所以必须有一条**逐条核对**的跨层用例。

⚠️ **怎么核对的**：**不是手搓正则去猜 TS 的字面量**（那会随 TS 写法漂移）
→ 而是**让 node 直接 import 那一份 TS**（裸 node · 类型剥离默认开启）
→ 把它的常量**原样吐出** → 与 Python 的常量**逐条比**。

⚠️ **判据分型**：**许可型**（两份一致）+ **拒绝型**（负控制：改坏任一份都必须被抓住）
各一组 —— **没有负控制，正向断言就可能恒真**（比对函数坏了也照样绿）。
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from pipeline.export import (
    EXPORT_ARTIFACTS,
    EXPORT_ASPECT_ORDER,
    EXPORT_ASPECT_SIZES,
    EXPORT_COVER_FILENAME,
    EXPORT_FORMATION_FILENAME,
    EXPORT_VIDEO_FILENAMES,
)
from probes.probe_args import run_probe

#: **导出计划探针**的 node 参数（裸 node · 不带任何实验性标志）。
EXPORT_PLAN_PROBE_ARGS: tuple[str, ...] = (
    "./services/pipeline/tests/probes/export-plan-probe.mjs",
)


def _frontend_plan() -> dict[str, Any]:
    """取前端那一份导出常量（**由 node import 真 TS 模块**得到）。

    :returns: 前端常量字典
    """
    return json.loads(run_probe(EXPORT_PLAN_PROBE_ARGS))


def _assert_plan_matches(frontend: dict[str, Any]) -> None:
    """**逐条**核对前端那一份与 Python 真相源。

    :param frontend: 前端常量字典
    :raises AssertionError: 任一条对不上时
    """
    assert frontend["aspectOrder"] == list(EXPORT_ASPECT_ORDER), (
        "双版本的顺序对不上："
        f"前端 {frontend['aspectOrder']!r} ≠ Python {list(EXPORT_ASPECT_ORDER)!r}"
    )

    aspects = frontend["aspects"]
    assert sorted(aspects) == sorted(EXPORT_ASPECT_SIZES), (
        f"双版本的键对不上：前端 {sorted(aspects)!r} ≠ Python {sorted(EXPORT_ASPECT_SIZES)!r}"
    )
    for aspect, (width, height) in EXPORT_ASPECT_SIZES.items():
        spec = aspects[aspect]
        assert (spec["width"], spec["height"]) == (width, height), (
            f"{aspect} 的尺寸对不上："
            f"前端 {spec['width']}x{spec['height']} ≠ Python {width}x{height}"
        )
        assert spec["video"] == EXPORT_VIDEO_FILENAMES[aspect], (
            f"{aspect} 的视频文件名对不上：前端 {spec['video']!r} ≠ "
            f"Python {EXPORT_VIDEO_FILENAMES[aspect]!r}"
        )

    assert frontend["formationFilename"] == EXPORT_FORMATION_FILENAME, (
        f"队形图文件名对不上：前端 {frontend['formationFilename']!r} "
        f"≠ Python {EXPORT_FORMATION_FILENAME!r}"
    )
    assert frontend["coverFilename"] == EXPORT_COVER_FILENAME, (
        f"封面文件名对不上：前端 {frontend['coverFilename']!r} ≠ Python {EXPORT_COVER_FILENAME!r}"
    )

    expected_artifacts = [
        {"kind": kind, "filename": filename} for kind, filename in EXPORT_ARTIFACTS
    ]
    assert frontend["artifacts"] == expected_artifacts, (
        f"产物清单对不上：前端 {frontend['artifacts']!r} ≠ Python {expected_artifacts!r}"
    )


def test_frontend_export_plan_matches_the_python_source_of_truth() -> None:
    """**前端那一份与 Python 真相源逐条一致**（许可型）。

    **若有人只改了其中一份**，这条立刻变红。
    """
    _assert_plan_matches(_frontend_plan())


@pytest.mark.parametrize(
    ("mutation", "label"),
    [
        ("aspect_order", "双版本顺序反了"),
        ("aspect_size", "双版本尺寸错一个"),
        ("video_filename", "视频文件名错一个"),
        ("formation_filename", "队形图文件名错一个"),
        ("cover_filename", "封面文件名错一个"),
        ("artifact_missing", "产物少一个"),
        ("artifact_filename", "产物的文件名对不上"),
    ],
)
def test_the_cross_layer_guard_catches_a_diverged_frontend(mutation: str, label: str) -> None:
    """**负控制**：前端那一份被改坏时，跨层判据**必须**抓住（拒绝型）。

    ⚠️ **为什么这条要紧**：正向断言若恒真（比对函数写坏了 / 比的不是那份常量）
    → 「两份不许分叉」这条约束就是**空的**。
    → 这里把前端那份**逐个维度改坏** → 每一种都必须被抓住。

    :param mutation: 变异维度
    :param label: 变异的中文说明
    """
    frontend = _frontend_plan()

    if mutation == "aspect_order":
        frontend["aspectOrder"] = list(reversed(frontend["aspectOrder"]))
    elif mutation == "aspect_size":
        aspect = EXPORT_ASPECT_ORDER[0]
        frontend["aspects"][aspect]["width"] += 2
    elif mutation == "video_filename":
        aspect = EXPORT_ASPECT_ORDER[0]
        frontend["aspects"][aspect]["video"] = "not-the-same.mp4"
    elif mutation == "formation_filename":
        frontend["formationFilename"] = "not-the-same.png"
    elif mutation == "cover_filename":
        frontend["coverFilename"] = "not-the-same.jpg"
    elif mutation == "artifact_missing":
        frontend["artifacts"] = frontend["artifacts"][:-1]
    elif mutation == "artifact_filename":
        frontend["artifacts"][0]["filename"] = "not-the-same.mp4"
    else:  # pragma: no cover - 参数化穷举 · 不该走到
        raise AssertionError(f"未知的变异维度：{mutation}")

    with pytest.raises(AssertionError):
        _assert_plan_matches(frontend)


__all__ = [
    "test_frontend_export_plan_matches_the_python_source_of_truth",
    "test_the_cross_layer_guard_catches_a_diverged_frontend",
]
