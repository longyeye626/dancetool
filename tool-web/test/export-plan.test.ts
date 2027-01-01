/**
 * **导出那一格**（实施计划 **§11** · 阶段 ⑧ · **T27**）的**纯逻辑**判据。
 *
 * ⚠️ **判据分型**：
 * · 「帧循环是**开区间**」= **公式型**（`i < frameCount` → **不多渲一帧**）；
 * · 「ffmpeg 参数**逐字**对（含 `-an` 与 bt709）」= **公式型**；
 * · 「像素管道把行翻过来」= **公式型**；
 * · 「封面按 point part / 自洽性挑」= **拒绝型**（挑错帧 → 封面不可用）。
 *
 * ⚠️ **本仓没有浏览器 MCP、不新增依赖** → 真跑 Playwright + ffmpeg 的那部分
 *   在 `services/tool-worker/tests/test_worker_export_integration.py`
 *   （**可选集成测试** · 默认**跳过并打印原因**）。
 */
import { describe, expect, it } from 'vitest';

import { selectCoverFrame, type CoverCandidate } from '../src/export/cover';
import { buildCoverCandidates } from '../src/export/cover-metrics';
import {
  buildFfmpegArgs,
  EXPORT_ASPECTS,
  EXPORT_ASPECT_ORDER,
  frameIndices,
  frameTime,
} from '../src/export/plan';
import { parseExportParams } from '../src/export/params';
import { flipRowsVertically, toBase64 } from '../src/export/pixels';

describe('导出的帧循环（§11.2 · 上界开区间）', () => {
  it('共 frameCount 帧 · 最后一帧是 frameCount-1', () => {
    const indices = frameIndices(4);
    expect(indices).toEqual([0, 1, 2, 3]);
    expect(indices[indices.length - 1]).toBe(3);
  });

  it('**不多渲一帧**（反例：上界写成闭区间）', () => {
    expect(frameIndices(4)).toHaveLength(4);
    expect(frameIndices(4)).not.toContain(4);
  });

  it('零帧 → 空列表（不许凭空多渲一帧）', () => {
    expect(frameIndices(0)).toEqual([]);
  });

  it('时刻 = 帧号 ÷ fps（**秒**）', () => {
    expect(frameTime(0, 30)).toBe(0);
    expect(frameTime(30, 30)).toBe(1);
    expect(frameTime(15, 30)).toBe(0.5);
  });
});

describe('ffmpeg 参数（§11.2 · 逐字）', () => {
  const args = buildFfmpegArgs({
    output: 'landscape.mp4',
    width: 1920,
    height: 1080,
    fps: 30,
  });

  it('**逐字**按规格（顺序 + 取值）', () => {
    expect(args).toEqual([
      // ⚠️ **`-y`**（审计 CC1 · P1）：重导出时输出**已存在** → 必须**覆盖**
      //   （否则 ffmpeg 拒写却报退出码 0 → 旧产物冒充新产物）。
      '-y',
      // ⚠️ **`-nostdin`**：关掉 ffmpeg 的键盘交互（它会从 stdin 偷字节）。
      '-nostdin',
      '-f',
      'rawvideo',
      '-pix_fmt',
      'rgba',
      '-s',
      '1920x1080',
      '-r',
      '30',
      '-i',
      '-',
      '-c:v',
      'libx264',
      '-pix_fmt',
      'yuv420p',
      '-an',
      '-color_primaries',
      'bt709',
      '-color_trc',
      'bt709',
      '-colorspace',
      'bt709',
      'landscape.mp4',
    ]);
  });

  it('**无声**（`-an` · R7）', () => {
    expect(args).toContain('-an');
  });

  it('**`-y`**（审计 CC1 · P1）：输出**已存在**时**覆盖**（重导出必须真的重导）', () => {
    expect(args).toContain('-y');
  });

  it('**`-nostdin`**：关掉 ffmpeg 的键盘交互（它会从 stdin **偷字节**）', () => {
    expect(args).toContain('-nostdin');
  });

  it('**色彩空间显式 bt709**（浏览器 sRGB → ffmpeg 默认转换会偏色）', () => {
    expect(args.filter((item) => item === 'bt709')).toHaveLength(3);
  });

  it('**yuv420p**（兼容手机浏览器）', () => {
    expect(args).toContain('yuv420p');
  });
});

describe('双版本（R14）', () => {
  it('16:9 → 1920×1080 · 9:16 → 1080×1920', () => {
    expect(EXPORT_ASPECTS['16:9']).toEqual({
      width: 1920,
      height: 1080,
      video: 'landscape.mp4',
    });
    expect(EXPORT_ASPECTS['9:16']).toEqual({
      width: 1080,
      height: 1920,
      video: 'portrait.mp4',
    });
  });

  it('两个版本都在（不许漏一个）', () => {
    expect([...EXPORT_ASPECT_ORDER].sort()).toEqual(['16:9', '9:16']);
  });
});

describe('像素管道（WebGL 行序 → 视频行序）', () => {
  it('把行**翻过来**（自下而上 → 自上而下）', () => {
    const width = 2;
    const height = 2;
    const pixels = new Uint8Array([
      1, 1, 1, 1, 2, 2, 2, 2, // 底行
      3, 3, 3, 3, 4, 4, 4, 4, // 顶行
    ]);
    const flipped = flipRowsVertically(pixels, width, height);
    expect([...flipped]).toEqual([3, 3, 3, 3, 4, 4, 4, 4, 1, 1, 1, 1, 2, 2, 2, 2]);
  });

  it('不改原缓冲（纯函数）', () => {
    const pixels = new Uint8Array([1, 2, 3, 4, 5, 6, 7, 8]);
    flipRowsVertically(pixels, 2, 1);
    expect([...pixels]).toEqual([1, 2, 3, 4, 5, 6, 7, 8]);
  });

  it('base64 编码（**逐块** → 不爆调用栈）', () => {
    const bytes = new Uint8Array([104, 105]);
    expect(toBase64(bytes)).toBe('aGk=');
  });
});

describe('封面帧的挑选（§11.4）', () => {
  const candidates: CoverCandidate[] = [
    { frame: 0, footLift: 0.5, consistency: 0.9 },
    { frame: 30, footLift: 0.9, consistency: 0.1 },
    { frame: 60, footLift: 0.0, consistency: 0.8 },
    { frame: 90, footLift: 0.0, consistency: 0.95 },
    { frame: 120, footLift: 0.0, consistency: 0.99 },
  ];

  it('有 point part → **中点附近**那一段里挑', () => {
    // point part = [1.0s, 2.0s) → 帧 30 ~ 59（30 fps）
    const frame = selectCoverFrame(candidates, { start: 1, end: 2 }, 30);
    expect(frame).toBe(30);
  });

  it('**没有 point part** → 全曲**自洽性最高**的一帧', () => {
    const frame = selectCoverFrame(candidates, null, 30);
    expect(frame).toBe(120);
  });

  it('区间内**双脚离地高度最小**优先于自洽性', () => {
    const inside: CoverCandidate[] = [
      { frame: 30, footLift: 0.2, consistency: 0.99 },
      { frame: 31, footLift: 0.0, consistency: 0.5 },
    ];
    const frame = selectCoverFrame(inside, { start: 1, end: 2 }, 30);
    expect(frame).toBe(31);
  });

  it('没有候选 → `null`（不许瞎挑）', () => {
    expect(selectCoverFrame([], null, 30)).toBeNull();
  });

  it('point part 里一帧都没有 → 退回全曲（不许挑不出）', () => {
    const frame = selectCoverFrame(candidates, { start: 100, end: 200 }, 30);
    expect(frame).toBe(120);
  });
});

describe('没有 full 轨 → 一个指标都没有', () => {
  it('指标函数对空包返回空列表（不猜）', () => {
    const empty = {
      choreo: { tracks: [] },
    } as unknown as Parameters<typeof buildCoverCandidates>[0];
    expect(buildCoverCandidates(empty)).toEqual([]);
  });
});

describe('导出页的 URL 参数（§11.2）', () => {
  it('比例与尺寸按后端给的取值机', () => {
    const params = parseExportParams('?material=abc&aspect=9:16');
    expect(params.aspect).toBe('9:16');
    expect(params.width).toBe(1080);
    expect(params.height).toBe(1920);
    expect(params.materialId).toBe('abc');
  });

  it('非法比例 → 回落到 16:9（不抛错）', () => {
    const params = parseExportParams('?material=abc&aspect=4:3');
    expect(params.aspect).toBe('16:9');
  });
});