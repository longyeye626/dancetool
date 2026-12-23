"""`pipeline.generated` —— **由脚本生成的模型包**（`AGENTS.md` §7.2「不得手改生成产物」）。

本目录里的 `material_models.py` 由 `scripts/generate-models.py` 从
`schema/material.schema.json`（唯一真相源）生成 —— **不要手改**，改 schema 后重新生成。
本文件本身是**手写**的（只是让这个目录成为一个正规包）。
"""

from __future__ import annotations
