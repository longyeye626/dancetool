"""行尾契约（审计 AD3 · P2）—— Python 生成器必须写 **LF**。

⚠️ **为什么要有这个文件**：`datamodel-codegen` 走 Python 的**文本模式**写文件 →
  Windows 上默认把 `\n` 翻译成 `\r\n` → 产物是 CRLF；
  而 `.gitattributes` 把该产物钉成 `text eol=lf`（检出态 = LF）→
  两者冲突 → git 报**假 M**（内容逐字节一致，只是行尾不同）→
  「跑完门禁后 `git status --porcelain` 为空」这条判据**在全新 clone 上不成立**。

→ 修法 = **生成器写 LF**（与 `scripts/generate-types.ts` 同口径）→ 产出 / 属性 / 检出态三处一致。
→ 本文件守住那件事：**规范化函数真的把 CRLF 改成 LF**，且**入库的产物本身就是 LF**。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[3]
GENERATOR = ROOT / "scripts" / "generate-models.py"
GENERATED = ROOT / "services" / "pipeline" / "src" / "pipeline" / "generated" / "material_models.py"


def _load_generator() -> ModuleType:
    """加载 `scripts/generate-models.py`（**不执行 main** —— 模块名不是 `__main__`）。

    :returns: 生成器模块
    """
    spec = importlib.util.spec_from_file_location("dancetool_generate_models", GENERATOR)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载生成器：{GENERATOR}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_normalize_to_lf_rewrites_crlf(tmp_path: Path) -> None:
    """CRLF 文件 → 被规范成 LF。"""
    module = _load_generator()
    target = tmp_path / "material_models.py"
    target.write_bytes(b"a = 1\r\nb = 2\r\n")
    assert module.normalize_to_lf(target) is True
    assert target.read_bytes() == b"a = 1\nb = 2\n"


def test_normalize_to_lf_is_idempotent(tmp_path: Path) -> None:
    """本来就是 LF 的文件 → **不改写**（返回 False）。"""
    module = _load_generator()
    target = tmp_path / "material_models.py"
    target.write_bytes(b"a = 1\nb = 2\n")
    assert module.normalize_to_lf(target) is False
    assert target.read_bytes() == b"a = 1\nb = 2\n"


def test_generated_models_file_has_no_carriage_return() -> None:
    """**入库的产物本身**没有 CR（与 `.gitattributes` 的 `text eol=lf` 一致）。"""
    data = GENERATED.read_bytes()
    assert b"\r" not in data
    assert len(data) > 0
