"""**跨层契约断言**（审计 **AM2 · P2**）—— 帧率策略的产出**必须能过本仓自己的两个校验器**。

⚠️ **为什么要有这个文件**：`choreo.fps` 在 `schema/material.schema.json` 里是
  `{"type": "integer", "minimum": 1, "maximum": 240}`，生成的 Pydantic 模型同样要求 `int`
  → 而第四十轮实测：**§5.5.0 的「原样」读法 + T11 自选的「25 ~ 50 空档 → 原样」**
  会让 29.97 / 23.976 的源产出**非整数** `choreo.fps` → **ajv 与 Pydantic 都当场拒包**
  → 素材在**组装 / 入库边界**被拒（不是渲染期才发现）。
  → 「登记了」不等于「会被做」：**只要这条断言在，AM2 就不可能复发**。

→ 本文件用**本仓自己的两个校验器**验一遍（**不是手搓一个正则**）：
  · **ajv**：走 `schema/material.schema.json`（**唯一真相源**）+ 根 `package.json` 的 ajv 8；
  · **Pydantic**：走 `pipeline/generated/material_models.py`（**仓内生成物**）。

⚠️ **判据分型**：本文件是**许可型**（通过）+ **拒绝型**（负控制）各一组 ——
  **没有负控制，正向断言就是恒真的**（校验器若坏了，「通过」也照样绿）。
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from pipeline.generated.material_models import Material
from pipeline.ingest import resolve_target_fps
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[3]
SCHEMA_PATH = ROOT / "schema" / "material.schema.json"
FIXTURE_PACKAGE = ROOT / "packages" / "material" / "fixtures" / "v1-minimal" / "package.json"

#: 用**仓内 ajv** 校验整包的探针脚本（与 `packages/material/src/core/validate.ts` **同款选项**）。
#: ⚠️ `ajv` 与 `ajv-formats` 是**根 `package.json` 的 devDependency** → 模块解析只到仓库根。
_AJV_PROBE = """
import Ajv2020 from 'ajv/dist/2020.js';
import addFormats from 'ajv-formats';
import { readFileSync } from 'node:fs';

const schema = JSON.parse(readFileSync('schema/material.schema.json', 'utf8'));
const ajv = new Ajv2020({ allErrors: true, strict: true, strictRequired: false });
addFormats(ajv);
const validate = ajv.compile(schema);

let raw = '';
for await (const chunk of process.stdin) {
  raw += chunk;
}
const pkg = JSON.parse(raw);
const ok = validate(pkg);
process.stdout.write(
  JSON.stringify({
    ok,
    errors: (validate.errors ?? []).map((e) => ({ path: e.instancePath, message: e.message })),
  }),
);
"""

#: 源帧率 → 目标帧率的**取样**（覆盖 §5.5.0 的每一档 + 边界）。
SOURCE_FPS_SAMPLES = [
    23.976,
    24.0,
    24.5,
    24.9,
    25.0,
    25.5,
    29.97,
    30.0,
    40.0,
    48.0,
    49.9,
    50.0,
    50.0001,
    59.94,
    60.0,
    120.0,
]


def _package_with_fps(fps: float) -> dict[str, Any]:
    """取一个**合法的最小包**，把 `choreo.fps` 换成给定值。

    :param fps: 包内帧率
    :returns: 包字典
    """
    package = json.loads(FIXTURE_PACKAGE.read_text(encoding="utf-8"))
    package["choreo"]["fps"] = fps
    return package


def _ajv_validate(package: dict[str, Any]) -> dict[str, Any]:
    """用**仓内 ajv + 仓内 schema** 校验一个包。

    :param package: 包字典
    :returns: `{"ok": bool, "errors": [...]}`
    :raises RuntimeError: node 不可用 / 探针执行失败时
    """
    node = shutil.which("node")
    if node is None:
        raise RuntimeError(
            "本仓的 ajv 校验需要 node —— **没有 node 就无法验这条跨层断言**"
            "（门禁本身也依赖 node，故此处判**失败**而不是静默跳过）"
        )
    completed = subprocess.run(
        [node, "--input-type=module", "-e", _AJV_PROBE],
        cwd=ROOT,
        input=json.dumps(package).encode("utf-8"),
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"ajv 探针执行失败（退出码 {completed.returncode}）："
            f"{completed.stderr.decode('utf-8', 'replace')}"
        )
    return json.loads(completed.stdout.decode("utf-8"))


def test_schema_declares_fps_as_integer() -> None:
    """**唯一真相源**里 `choreo.fps` 就是 `integer`（不是手搓正则，直接读 schema）。"""
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    fps_schema = schema["$defs"]["choreo"]["properties"]["fps"]

    assert fps_schema["type"] == "integer"
    assert fps_schema["minimum"] == 1
    assert fps_schema["maximum"] == 240


@pytest.mark.parametrize("source_fps", SOURCE_FPS_SAMPLES)
def test_target_fps_passes_both_repo_validators(source_fps: float) -> None:
    """**帧率策略的产出 → 必须同时过 ajv 与 Pydantic**（审计 AM2 的跨层断言）。

    ⚠️ 这条就是**「登记了 ≠ 会被做」的对立面**：策略改了、schema 改了、生成物改了，
    只要这条断言在，**非整数的 `choreo.fps` 就进不了包**。
    """
    target = resolve_target_fps(source_fps)
    package = _package_with_fps(target)

    ajv_result = _ajv_validate(package)
    assert ajv_result["ok"], f"源 {source_fps} → 目标 {target} 被 ajv 拒绝：{ajv_result['errors']}"

    Material.model_validate(package)


def test_non_integer_fps_is_rejected_by_both_validators() -> None:
    """**负控制**：`fps = 29.97` → **ajv 与 Pydantic 都必须拒**（证明上面那组断言有牙）。"""
    package = _package_with_fps(29.97)

    ajv_result = _ajv_validate(package)
    assert not ajv_result["ok"], "ajv 居然放行了非整数 fps → 正向断言不可信"
    assert any("integer" in str(error.get("message", "")) for error in ajv_result["errors"])

    with pytest.raises(ValidationError):
        Material.model_validate(package)
