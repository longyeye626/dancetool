"""`pipeline/pose.py` 的单测（阶段 ② · T13）。

覆盖**六条硬约束**：

1. **模型缺失 → 明确抛错**（不静默、不自动降级）；
2. **缓存命中 → 不联网**（缓存是唯一的离线路径）；
3. **未命中 → 明确下载**（下载失败也**明确抛错**）—— 「阶段 ② 不联网」的**唯一例外**；
4. **PyAV 解码 → 逐帧喂给 VIDEO 模式**（时间戳**严格递增**、帧号连续）；
5. **帧率只有一个真相源**（复用 `pipeline.ingest.resolve_target_fps`）；
6. **源片守卫沿用 `pipeline/store.py` 同一套**（不另写一份）。

⚠️ 本文件**默认不依赖真模型、不联网**：MediaPipe 那条用**假解算器**接缝喂合成 landmark；
真推理是**环境变量开启**的**可选用例**（`DANCETOOL_RUN_MEDIAPIPE_TESTS=1`）。
"""

from __future__ import annotations

import hashlib
import itertools
import json
import os
import subprocess
import threading
from collections.abc import Iterator, Sequence
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from pipeline import pose
from pipeline.ingest import resolve_target_fps
from pipeline.joints import JOINT_NAMES, MpLandmark
from pipeline.pose import (
    MODEL_ASSET_URLS,
    MODEL_VERSION,
    ModelDownloadError,
    ModelNotFoundError,
    PoseTrack,
    VideoDecodeError,
    ensure_model,
    extract_pose,
    iter_decoded_frames,
    model_asset_filename,
    model_cache_dir,
    resolve_model_path,
    write_pose_job,
)
from pipeline.store import SourceLeakError, Workspace
from source_guards import (
    ROTATION_PATTERN,
    assert_legal_python,
    assert_no_identifier_matching,
    assert_no_imported_module,
    assert_no_rotation_entry,
    module_identifiers,
    module_string_constants_normalized,
)
from synthetic_pose import (
    EXPECTED_PROJECT_POSITIONS,
    mp_landmarks_from_project,
    write_synthetic_video,
)

#: 源码目录（**单一真相源**的守卫用）。
SRC_DIR = Path(__file__).resolve().parents[1] / "src" / "pipeline"


class _FakeLandmarker:
    """假解算器（**接缝**：让核心逻辑不必依赖真模型）。

    :param landmarks: 每帧要吐的 landmark（空元组 = 本帧没检出人）
    :param undetected_frames: 第几帧「没检出人」
    """

    def __init__(
        self,
        landmarks: Sequence[MpLandmark] | None = None,
        *,
        undetected_frames: frozenset[int] = frozenset(),
    ) -> None:
        self._landmarks = tuple(landmarks) if landmarks is not None else mp_landmarks_from_project()
        self._undetected = undetected_frames
        self.calls: list[int] = []

    def landmarks_at(self, image: Any, timestamp_ms: int) -> Sequence[MpLandmark]:
        """记录调用并返回该帧的 landmark。"""
        self.calls.append(timestamp_ms)
        if len(self.calls) - 1 in self._undetected:
            return ()
        return self._landmarks


class _CountingHandler(BaseHTTPRequestHandler):
    """数命中次数的 HTTP 处理器（给「下载一次、之后走缓存」当证据）。"""

    hits = 0
    payload = b"fake-pose-model-bytes"
    status = 200

    def do_GET(self) -> None:
        """回一个固定响应。"""
        type(self).hits += 1
        self.send_response(type(self).status)
        self.send_header("Content-Length", str(len(type(self).payload)))
        self.end_headers()
        self.wfile.write(type(self).payload)

    def log_message(self, format: str, *args: Any) -> None:
        """闭嘴（测试输出保持干净）。"""
        return


def _serve(handler: type[BaseHTTPRequestHandler]) -> Iterator[tuple[str, ThreadingHTTPServer]]:
    """起一个本地 HTTP 服务（**127.0.0.1**，只在本机回环）。

    :param handler: 处理器类
    :returns: (base_url, server) —— 用完请 `close()`
    """
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[0], server.server_address[1]
    try:
        yield f"http://{host}:{port}/model.task", server
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture
def local_server() -> Iterator[tuple[str, ThreadingHTTPServer]]:
    """本地 HTTP 服务夹具。"""
    yield from _serve(_CountingHandler)


def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """把 `urlopen` 换成「一被调用就炸」—— 任何联网行为都会立刻暴露。"""

    def _boom(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("这一步**不许联网**，但代码发起了网络请求")

    monkeypatch.setattr(pose.urllib.request, "urlopen", _boom)


# ------------------------------------------------- ① 模型缺失 → 明确抛错


def test_missing_model_raises_explicitly(tmp_path: Path) -> None:
    """缓存里没有权重且**不允许下载** → **明确抛错**（不静默、不自动降级）。"""
    with pytest.raises(ModelNotFoundError):
        ensure_model("lite", cache_dir=tmp_path, allow_download=False)


def test_resolve_model_path_returns_none_when_not_cached(tmp_path: Path) -> None:
    """缓存未命中 → `None`（不是抛错，也不是返回一个不存在的路径）。"""
    assert resolve_model_path("lite", cache_dir=tmp_path) is None


def test_default_model_cache_lives_outside_the_repository() -> None:
    """**默认缓存目录不在仓库里** → `.task` 权重不可能被 `git add` 带进去。"""
    repo_root = Path(__file__).resolve().parents[3]
    default_cache = model_cache_dir()
    assert repo_root not in default_cache.parents
    assert default_cache != repo_root


def test_model_cache_env_var_is_honoured(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """缓存目录**唯一**的可配置入口 = 环境变量（不写死机器路径）。"""
    monkeypatch.setenv("DANCETOOL_MODEL_CACHE", str(tmp_path))
    assert model_cache_dir() == tmp_path


# ------------------------------------------------- ② 缓存命中 → 不联网


def test_cached_model_does_not_go_online(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """**缓存命中 → 不联网**（证据：`urlopen` 被换成「一调用就炸」）。"""
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / model_asset_filename("lite")).write_bytes(b"cached-model")
    _no_network(monkeypatch)

    path = ensure_model("lite", cache_dir=cache)

    assert path == cache / model_asset_filename("lite")
    assert path.read_bytes() == b"cached-model"


# ------------------------------------------------- ③ 未命中 → 明确下载


def test_model_is_downloaded_once_and_then_served_from_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    local_server: tuple[str, ThreadingHTTPServer],
) -> None:
    """**未命中 → 下载一次；之后走缓存 → 不再下载**（命中数 = 1）。"""
    base_url, _server = local_server
    monkeypatch.setattr(pose, "MODEL_ASSET_URLS", {"lite": base_url})
    _CountingHandler.hits = 0

    cache = tmp_path / "cache"
    first = ensure_model("lite", cache_dir=cache)
    second = ensure_model("lite", cache_dir=cache)

    assert first == second == cache / model_asset_filename("lite")
    assert first.read_bytes() == _CountingHandler.payload
    assert _CountingHandler.hits == 1, "第二次不该再下载（缓存命中）"


def test_download_failure_raises_explicitly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**下载失败 → 明确抛错**（不静默、不留半个文件）。"""

    class _FailingHandler(_CountingHandler):
        status = 500

    for base_url, _server in _serve(_FailingHandler):
        monkeypatch.setattr(pose, "MODEL_ASSET_URLS", {"lite": base_url})
        cache = tmp_path / "cache"
        with pytest.raises(ModelDownloadError):
            ensure_model("lite", cache_dir=cache)
        assert not (cache / model_asset_filename("lite")).exists()
        assert not (cache / f"{model_asset_filename('lite')}.part").exists()


# ------------------------------------------------- ④ PyAV 解码 + VIDEO 模式时间戳


def test_decode_rejects_a_non_video_file(tmp_path: Path) -> None:
    """不是视频 → **明确抛错**。"""
    bogus = tmp_path / "not-a-video.mp4"
    bogus.write_text("这根本不是视频", encoding="utf-8")
    with pytest.raises(VideoDecodeError):
        list(iter_decoded_frames(bogus, fps=30))


def test_decode_rejects_a_video_without_frames(tmp_path: Path) -> None:
    """**视频里一帧都没有** → **明确抛错**（不静默返回空结果）。"""
    import av

    path = tmp_path / "empty.mp4"
    container = av.open(str(path), "w")
    stream = container.add_stream("libx264", rate=30)
    stream.width = 64
    stream.height = 64
    stream.pix_fmt = "yuv420p"
    container.close()

    with pytest.raises(VideoDecodeError):
        list(iter_decoded_frames(path, fps=30))


def test_decode_rejects_a_fps_mismatch(tmp_path: Path) -> None:
    """视频帧率与包内帧率**对不上** → **明确报错**（时间轴会整体错位，不能放行）。"""
    video = write_synthetic_video(tmp_path / "clip.mp4", frames=4, fps=25)
    with pytest.raises(VideoDecodeError):
        list(iter_decoded_frames(video, fps=30))


def test_decode_produces_continuous_frames_and_monotonic_timestamps(tmp_path: Path) -> None:
    """帧号连续、时间戳**严格递增**（VIDEO 模式靠它推进）。"""
    video = write_synthetic_video(tmp_path / "clip.mp4", frames=5, fps=30)
    frames = list(iter_decoded_frames(video, fps=30))

    assert [frame.index for frame in frames] == [0, 1, 2, 3, 4]
    assert [frame.timestamp_ms for frame in frames] == [0, 33, 67, 100, 133]
    assert all(
        later.timestamp_ms > earlier.timestamp_ms for earlier, later in itertools.pairwise(frames)
    )
    assert frames[1].timestamp == pytest.approx(1 / 30)


# ------------------------------------------------- ⑤ 抽取：映射 / 帧率 / 未检出


def test_extract_pose_maps_landmarks_to_nineteen_joints(tmp_path: Path) -> None:
    """**33 → 19 映射**在真实链路上生效（位置与手算期望一致）。"""
    video = write_synthetic_video(tmp_path / "clip.mp4", frames=3, fps=30)
    landmarker = _FakeLandmarker()

    track = extract_pose(video, source_fps=30, landmarker=landmarker)

    assert track.frame_count == 3
    frame = track.frames[0]
    assert frame.detected is True
    assert frame.joints is not None
    assert len(frame.joints.joints) == 19
    for name in JOINT_NAMES:
        expected = EXPECTED_PROJECT_POSITIONS[name]
        actual = frame.joints.position_of(name)
        assert actual is not None, name
        assert actual[0] == pytest.approx(expected[0], abs=1e-9)
        assert actual[1] == pytest.approx(expected[1], abs=1e-9)
        assert actual[2] == pytest.approx(expected[2], abs=1e-9)


def test_extract_pose_marks_undetected_frames(tmp_path: Path) -> None:
    """本帧**没检出人** → `detected = False` 且关节为 `None`（**不拿 0 冒充**）。"""
    video = write_synthetic_video(tmp_path / "clip.mp4", frames=3, fps=30)
    landmarker = _FakeLandmarker(undetected_frames=frozenset({1}))

    track = extract_pose(video, source_fps=30, landmarker=landmarker)

    assert [frame.detected for frame in track.frames] == [True, False, True]
    assert track.frames[1].joints is None


@pytest.mark.parametrize(
    ("source_fps", "package_fps"),
    [
        (29.97, 30),
        (23.976, 24),
        (24.9, 25),
        (50.0, 60),
    ],
)
def test_extract_pose_reuses_the_shared_fps_mapping(
    tmp_path: Path, source_fps: float, package_fps: int
) -> None:
    """**帧率只有一个真相源**（`resolve_target_fps`）。

    ⚠️ 最后一档（源 50 fps → 包内 **60**）是**能识破「另写一份帧率映射」**的那一档：
    任何「自己 round 一下」的实现都会得出 50 → 与视频的 60 fps 对不上 → **报错**。
    """
    video = write_synthetic_video(tmp_path / f"clip_{package_fps}.mp4", frames=3, fps=package_fps)
    landmarker = _FakeLandmarker()

    track = extract_pose(video, source_fps=source_fps, landmarker=landmarker)

    assert track.fps == resolve_target_fps(source_fps)
    assert track.fps == package_fps
    assert track.frames[1].timestamp == pytest.approx(1 / package_fps)


def test_extract_pose_feeds_the_landmarker_with_increasing_timestamps(tmp_path: Path) -> None:
    """喂给解算器的**时间戳严格递增**（VIDEO 模式的前提；IMAGE 模式没有这个约束）。"""
    video = write_synthetic_video(tmp_path / "clip.mp4", frames=5, fps=30)
    landmarker = _FakeLandmarker()

    extract_pose(video, source_fps=30, landmarker=landmarker)

    assert landmarker.calls == [0, 33, 67, 100, 133]


def test_extract_pose_uses_the_store_guard_for_source_videos(tmp_path: Path) -> None:
    """**源片守卫沿用 `store.py` 同一套**（视频落在 `materials/` 里 → 拒绝）。"""
    workspace = Workspace(tmp_path / "ws")
    workspace.ensure_layout()
    materials = workspace.materials_root
    materials.mkdir(parents=True, exist_ok=True)
    video = write_synthetic_video(materials / "leak.mp4", frames=2, fps=30)

    with pytest.raises(SourceLeakError):
        extract_pose(video, source_fps=30, landmarker=_FakeLandmarker(), workspace=workspace)


# ------------------------------------------------- ⑥ 作业侧记录 / 单一真相源


def test_write_pose_job_writes_a_job_side_record(tmp_path: Path) -> None:
    """作业侧记录落在 `jobs/<job_id>/pose.json`（**不进素材包**）。"""
    video = write_synthetic_video(tmp_path / "clip.mp4", frames=2, fps=30)
    track = extract_pose(video, source_fps=30, landmarker=_FakeLandmarker())
    workspace = Workspace(tmp_path / "ws")

    path = write_pose_job(workspace=workspace, job_id="job_001", track=track)

    assert path == workspace.job_file("job_001", "pose.json")
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["fps"] == 30
    assert payload["frame_count"] == 2
    assert payload["joint_names"] == list(JOINT_NAMES)
    assert len(payload["frames"][0]["joints"]) == 19


def test_pose_does_not_read_the_beat_products() -> None:
    """**T13 不读 `beats.py` 的任何产物**（审计 §7V.2 第 10 / 11 条）。

    ⚠️ **AST 级**（第四十八轮 **AU3**）：原先的判据是**行前缀匹配**
    （「取以 import / from 开头的行 → 看里面有没有 'beats'」）→ **多行**写法
    `from pipeline import (\n    beats,\n)` **整条绕过** → 守卫失明
    （审计实测：`pose.py` 改多行导入 → **全套用例全绿**）。
    → 现在按**导入的语法节点**（`ast.Import` / `ast.ImportFrom`）判定。

    **若把这条退回「逐行前缀匹配」**，下面那条反例立刻变红。
    """
    for name in ("pose.py", "joints.py"):
        assert_no_imported_module(SRC_DIR / name, "beats", f"{name} 不该依赖 beats 产物")
        text = (SRC_DIR / name).read_text(encoding="utf-8")
        assert "downbeats" not in text, f"{name} 不该读 downbeats 检测值"
        assert "drift_markers" not in text, f"{name} 不该读 drift_markers"


def test_the_beat_import_guard_catches_the_multi_line_form_in_pose(tmp_path: Path) -> None:
    """**AU3 反例**：`pose.py` 改成**多行**导入节拍产物 → 守卫**必须**红。

    ⚠️ 审计实测（变异 **AU-M32**）：多行 `from pipeline import (beats,)` → **全套用例全绿**
    （变异存活）。

    **若把守卫退回「逐行前缀匹配」**，这条立刻变红。
    """
    source = (SRC_DIR / "pose.py").read_text(encoding="utf-8")
    mutated = tmp_path / "pose_mutated.py"
    mutated.write_text(
        source.replace(
            "from __future__ import annotations\n",
            "from __future__ import annotations\n\nfrom pipeline import (\n    beats,\n)\n",
            1,
        ),
        encoding="utf-8",
    )
    assert_legal_python(mutated)

    with pytest.raises(AssertionError):
        assert_no_imported_module(mutated, "beats", "pose.py 不该依赖 beats 产物")


def test_pose_does_not_implement_stage_rotation() -> None:
    """**`stage_rotation` 是 T17 的活**（整帧旋转）—— 本棒**不做**（别抢）。

    ⚠️ **大小写不敏感 + 行为级**（第四十四轮 **AQ5**：原先的子串匹配能被 `STAGE_ROTATION` 绕过）。
    """
    assert_no_identifier_matching(SRC_DIR / "pose.py", ROTATION_PATTERN, "stage_rotation 属 T17")
    assert_no_rotation_entry(pose, "stage_rotation 属 T17")


def test_pose_uses_the_video_running_mode() -> None:
    """**VIDEO 模式，不是 IMAGE 模式**（红线）—— **默认门禁就会红**（第四十四轮 **AQ3**）。

    ⚠️ 这条是**源码级**守卫：原先唯一的守门用例带着
    `@pytest.mark.skipif(os.environ.get("DANCETOOL_RUN_MEDIAPIPE_TESTS") != "1")`
    → **默认门禁（`check.mjs` 跑的就是 `pytest -q`，不设该变量）根本不执行它**
    → 一条**红线条级**的约束在 CI 里**没有任何断言在守**。

    ⚠️ **AST 级判定**（第四十五轮 **AR4** 的整改）：原先是「**全文小写子串**」
    → `RunningMode['IMAGE']`（枚举上**合法**）**绕过**了它 → 守卫**没有牙**。
    → 现在三条断言：
      ① **标识符**里**不得**出现精确的 `IMAGE`（**大小写敏感** → 不误伤 `mediapipe.Image`）；
      ② **不得**出现字符串常量 `'IMAGE'`（挡住**下标 / `getattr`** 写法）——
         **第四十六轮 AS9 的加固**：这一条改成**忽略大小写**的精确比较
         （`strip().upper() == "IMAGE"`）→ `RunningMode['Image']` / `['image']`
         这类**大小写变体**也**红**；**仍不误报** docstring 里的「IMAGE 模式」
         （那是**更长**的字符串）；
      ③ 必须出现 `VIDEO`。

    ⚠️ **边界（如实登记 · AS9）**：本守卫**只到「源码里出现的名字 / 字符串常量」这一层** ——
    **运行时反射**（`getattr(mod, "run" + "ning_mode")`）与**字符串拼出来的名字**仍然绕得过
    → 本守卫**不声称**能挡住那一类。
    """
    path = SRC_DIR / "pose.py"
    identifiers = module_identifiers(path)
    assert "IMAGE" not in identifiers, "IMAGE 模式与 VIDEO 模式结果不同 → 改了就红（标识符层面）"
    assert "VIDEO" in identifiers, "姿态必须跑在 VIDEO 模式（标识符层面）"
    assert "IMAGE" not in module_string_constants_normalized(path), (
        "字符串常量 'IMAGE'（**忽略大小写**）会绕过标识符判定"
        "（RunningMode['IMAGE'] / ['Image'] / getattr 写法）"
    )


def test_model_weights_never_enter_the_repository() -> None:
    """**`.task` 不进仓库**这条边界**有断言在守**（第四十四轮 **AQ6**）。

    ⚠️ 原先这条边界只由仓根 `.gitignore` **被动**兜底（被人顺手删一行就失效）
    → 现在**两头都断言**：`.gitignore` 里**含** `*.task`，且**索引里没有** `*.task`。
    """
    repo_root = Path(__file__).resolve().parents[3]
    gitignore = (repo_root / ".gitignore").read_text(encoding="utf-8")
    gitignore_lines = {line.strip() for line in gitignore.splitlines()}
    assert "*.task" in gitignore_lines, (
        "`.gitignore` 必须含一行 `*.task`（权重不入库的最后一道防线）"
    )

    result = subprocess.run(
        ["git", "ls-files"], cwd=repo_root, capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        pytest.skip(f"git 不可用，跳过仓库清单检查：{result.stderr.strip()}")
    offenders = [line for line in result.stdout.splitlines() if line.endswith(".task")]
    assert offenders == [], f"权重文件进了版本库：{offenders}"


def test_model_urls_are_version_pinned() -> None:
    """**权重 URL 钉版本**（第四十四轮 **AQ4**）—— **不写 `latest`**。"""
    for name, url in MODEL_ASSET_URLS.items():
        assert "/latest/" not in url, name
        assert f"/float16/{MODEL_VERSION}/" in url, name
        assert url.endswith(f"pose_landmarker_{name}.task"), name


def test_model_cache_filename_carries_the_version_segment() -> None:
    """**缓存文件名必须带版本段**（第四十五轮 **AR3**）—— 否则旧缓存会**重新命中**。

    ⚠️ 这条断言在 AR3 之前**不存在** → 把 `model_asset_filename` 改回不带版本段
    （第四十四轮 AQ4 整改前的写法）**全套单测照样全绿** →
    `pose.json` 里的 `model_url` 变成**谎话**（用的字节不是那条 URL 的）。
    """
    for name in MODEL_ASSET_URLS:
        filename = model_asset_filename(name)
        assert filename.endswith(".task"), name
        assert f"_v{MODEL_VERSION}" in filename, name
        # 文件名里的版本段必须与 URL 里的版本段**一致**（否则「URL ↔ 字节」对不上）
        url_version = MODEL_ASSET_URLS[name].split("/float16/")[1].split("/")[0]
        assert url_version == MODEL_VERSION, name
        assert filename.endswith(f"_v{url_version}.task"), name


def test_pose_job_records_the_model_identity(tmp_path: Path) -> None:
    """**权重身份要可追**（第四十四轮 **AQ4**）：`pose.json` 里记 `model_url` + `model_sha256`。"""
    cache = tmp_path / "cache"
    cache.mkdir()
    weights = cache / model_asset_filename("full")
    weights.write_bytes(b"fake-weights")
    video = write_synthetic_video(tmp_path / "clip.mp4", frames=2, fps=30)
    workspace = Workspace(tmp_path / "ws")

    track = extract_pose(
        video, source_fps=30, landmarker=_FakeLandmarker(), model_name="full", cache_dir=cache
    )
    path = write_pose_job(workspace=workspace, job_id="job_001", track=track)

    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["model"] == "full"
    assert payload["model_url"] == MODEL_ASSET_URLS["full"]
    assert payload["model_sha256"] == hashlib.sha256(b"fake-weights").hexdigest()


def test_pose_job_records_the_model_source_of_an_offline_weight(tmp_path: Path) -> None:
    """**离线放入的权重** → `model_source = "cache"`（第四十五轮 **AR7**）。

    ⚠️ 「缓存命中 ⇒ 字节来自那条 URL」这句保证在**离线路径**下**为假**：
    `model_url` 记的是**标称 URL**，不是字节的真实来源 → 以 `model_sha256` 为准。
    """
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / model_asset_filename("full")).write_bytes(b"fake-weights")
    video = write_synthetic_video(tmp_path / "clip.mp4", frames=2, fps=30)
    workspace = Workspace(tmp_path / "ws")

    track = extract_pose(
        video, source_fps=30, landmarker=_FakeLandmarker(), model_name="full", cache_dir=cache
    )
    path = write_pose_job(workspace=workspace, job_id="job_001", track=track)
    payload = json.loads(path.read_text(encoding="utf-8"))

    assert track.model_source == "cache"
    assert payload["model_source"] == "cache"
    # `model_url` 只是**标称来源** → 离线放入的权重**不代表**字节来自那条 URL
    assert payload["model_url"] == MODEL_ASSET_URLS["full"]
    assert payload["model_sha256"] == hashlib.sha256(b"fake-weights").hexdigest()


def test_pose_job_records_the_model_source_of_a_downloaded_weight(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    local_server: tuple[str, ThreadingHTTPServer],
) -> None:
    """**本次由本工具下载的权重** → `model_source = "download"`（字节**来自那条 URL**）。"""
    base_url, _server = local_server
    monkeypatch.setattr(pose, "MODEL_ASSET_URLS", {"lite": base_url})
    monkeypatch.setattr(pose, "build_mediapipe_landmarker", lambda **_kwargs: _FakeLandmarker())
    video = write_synthetic_video(tmp_path / "clip.mp4", frames=2, fps=30)
    cache = tmp_path / "cache"

    track = extract_pose(video, source_fps=30, model_name="lite", cache_dir=cache)

    assert track.model_source == "download"
    assert (cache / model_asset_filename("lite")).is_file()


# ------------------------------------------------- 可选：真 MediaPipe 推理


@pytest.mark.skipif(
    os.environ.get("DANCETOOL_RUN_MEDIAPIPE_TESTS") != "1",
    reason="可选集成测试：需显式设置 DANCETOOL_RUN_MEDIAPIPE_TESTS=1（默认不跑）",
)
def test_real_mediapipe_video_mode_runs(tmp_path: Path) -> None:
    """**真 MediaPipe 的 VIDEO 模式**跑一段合成视频（权重取不到就跳过）。

    ⚠️ 这条**不是门禁判据**（判据在 `test_joints.py`）—— 它证明的是「真链路能跑通」。
    """
    try:
        ensure_model("full", allow_download=True)
    except (ModelDownloadError, ModelNotFoundError) as exc:
        pytest.skip(f"模型权重取不到（这台机器可能连不上 Google 的模型仓库）：{exc}")

    video = write_synthetic_video(tmp_path / "clip.mp4", frames=3, fps=30)
    track = extract_pose(video, source_fps=30, model_name="full")

    assert track.frame_count == 3
    assert track.fps == 30
    assert [frame.timestamp_ms for frame in track.frames] == [0, 33, 67]


def test_pose_track_frame_count_property(tmp_path: Path) -> None:
    """`PoseTrack.frame_count` = 帧数（作业侧记录用）。"""
    video = write_synthetic_video(tmp_path / "clip.mp4", frames=2, fps=30)
    track = extract_pose(video, source_fps=30, landmarker=_FakeLandmarker())
    assert isinstance(track, PoseTrack)
    assert track.frame_count == len(track.frames)
