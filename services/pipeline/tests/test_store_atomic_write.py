"""**原子写的故障注入接缝**（审计 **BV5** · **P3**）。

⚠️ **病灶**：`atomic_write_bytes(..., unlink=)` 这个**接缝**只管「提交之后」的清理
→ `stage_bytes` 里**硬编码**了 `_unlink` → 「**临时文件落盘就失败**」这条
**最常见**的故障**注入不进去** → 接缝**半死** → 「清理失败不许静默」那条纪律
**没有牙**（残留路径**没人看得见**）。

⚠️ **本文件守三件事**：
① **落盘失败可注入**（刷盘接缝）→ 失败要**如实抛**；
② **清理失败可注入**（删除接缝）→ 残留路径**写进异常正文**（`AtomicWriteError.leftover`）；
③ **正控制**：不注入时**正常写成功**（不许把正常路径也搞坏）。

⚠️ **判据分型**：本文件是**拒绝型 + 许可型**断言（不抛错就算过 → 但要**比对**内容与残留）。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pipeline.store import AtomicWriteError, atomic_write_bytes


def _boom_fsync(_fd: int) -> None:
    """**刷盘失败**（故障注入探针）。

    :param _fd: 文件描述符（**不用**）
    :raises OSError: 总是
    """
    raise OSError("故障注入：刷盘失败")


def _boom_unlink(_path: Path) -> None:
    """**删除失败**（故障注入探针）。

    :param _path: 要删的文件（**不用**）
    :raises OSError: 总是
    """
    raise OSError("故障注入：删除失败")


def test_the_normal_write_still_succeeds(tmp_path: Path) -> None:
    """**正控制**：不注入 → 正常写成功（不许把正常路径也搞坏）。"""
    target = tmp_path / "package.json"
    atomic_write_bytes(target, b'{"ok": true}', tmp_dir=tmp_path / "tmp")
    assert target.read_bytes() == b'{"ok": true}'


def test_a_staging_failure_is_injectable(tmp_path: Path) -> None:
    """**「临时文件落盘就失败」可注入**（刷盘接缝）。

    ⚠️ **为什么承重**：这是**最常见**的故障（磁盘满 / 刷盘报错）
    → 它注入不进去 → 清理路径**没被测过** → 残留**无人认领**。

    :param tmp_path: 临时目录
    """
    target = tmp_path / "package.json"
    tmp = tmp_path / "tmp"
    with pytest.raises(OSError) as raised:
        atomic_write_bytes(target, b"payload", tmp_dir=tmp, fsync=_boom_fsync)
    assert not isinstance(raised.value, AtomicWriteError), (
        "清理**成功**时不许换成 `AtomicWriteError`（那口径是「清理也失败」）"
    )
    assert list(tmp.iterdir()) == [], "清理成功 → 临时目录里不许留残留"


def test_the_unlink_seam_reaches_the_staging_cleanup(tmp_path: Path) -> None:
    """**删除接缝真的接上了**（审计 **BV5** · **P3**）。

    ⚠️ **反例**：把 `stage_bytes` 里的 `do_unlink` 换回**硬编码的 `_unlink`**
    → 清理**成功** → 抛出去的是**原始的 OSError**（不是 `AtomicWriteError`）
    → 残留路径**没人看得见** → 本用例**红**。
    """
    target = tmp_path / "package.json"
    tmp = tmp_path / "tmp"
    with pytest.raises(AtomicWriteError) as raised:
        atomic_write_bytes(
            target,
            b"payload",
            tmp_dir=tmp,
            fsync=_boom_fsync,
            unlink=_boom_unlink,
        )
    leftover = raised.value.leftover
    assert leftover is not None, "清理失败 → 残留路径**必须**上报（不许静默）"
    assert Path(leftover).exists(), "残留文件**真的**还在盘上"
    assert Path(leftover).parent == tmp, (
        "残留**必须**在专用临时目录里（**不在素材目录内** → 不会让素材目录守卫判废）"
    )
    assert "残留" in str(raised.value), "残留路径**必须**写进异常正文（诊断要看得见）"


def test_stage_bytes_takes_the_unlink_seam_directly(tmp_path: Path) -> None:
    """**`stage_bytes` 自己也接得上**（第一阶段的清理不许硬编码）。

    ⚠️ **反例**：把 `stage_bytes` 的签名里删掉 `unlink` → 本用例**红**（TypeError）。
    """
    from pipeline.store import stage_bytes

    target = tmp_path / "package.json"
    tmp = tmp_path / "tmp"
    with pytest.raises(AtomicWriteError) as raised:
        stage_bytes(
            target,
            b"payload",
            tmp_dir=tmp,
            fsync=_boom_fsync,
            unlink=_boom_unlink,
        )
    assert raised.value.leftover is not None
