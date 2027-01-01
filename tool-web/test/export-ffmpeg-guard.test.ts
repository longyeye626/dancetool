/**
 * **导出那一格的「失败判定」与「目录边界」**（实施计划 **§11** · 阶段 ⑧ · **审计 CC1 / CC6**）。
 *
 * ⚠️ **判据分型**：
 * · 「ffmpeg **拒覆盖却报退出码 0**」= **拒绝型**（致命字样**必须**判成失败）；
 * · 「子进程提前退出 → **不许挂死**」= **拒绝型**（当场失败）；
 * · 「**兄弟目录同前缀**不算在目录里」= **拒绝型**（审计 CC6 的核心判据）。
 *
 * ⚠️ **为什么要有这个文件**：这两条都**不在**共享层、也不在浏览器里
 * → 真跑要 ffmpeg + 浏览器 → 能单测的那一半**必须抽成纯函数 / 可注入的替身**。
 */

import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

import {
  createFfmpegFailureGuard,
  detectFfmpegFailure,
  writeWithBackpressure,
} from '../scripts/export/ffmpeg-guard';
import { isInsideDirectory } from '../scripts/export/safe-path';

const TOOL_WEB_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const RENDER_TS = resolve(TOOL_WEB_ROOT, 'scripts', 'export', 'render.ts');

/** **永远不来 drain 的流**（模拟「子进程已经死了」）。 */
class NeverDrainingSink {
  /** **写进去**（永远说「要等背压」）。 */
  write(_chunk: Uint8Array): boolean {
    return false;
  }

  /** **等 drain**（**永远不来**）。 */
  once(_event: 'drain', _listener: () => void): unknown {
    return undefined;
  }
}

/** **过一会儿才来 drain 的流**。 */
class DrainingSink {
  private readonly listeners: (() => void)[] = [];

  /** **写进去**（说「要等背压」）。 */
  write(_chunk: Uint8Array): boolean {
    return false;
  }

  /** **等 drain**（记下来 · 事后放行）。 */
  once(_event: 'drain', listener: () => void): unknown {
    this.listeners.push(listener);
    return undefined;
  }

  /** **放行 drain**。 */
  release(): void {
    for (const listener of this.listeners) listener();
  }
}

describe('ffmpeg 的失败判定（审计 CC1 · P1 · 退出码是 0 的那一路）', () => {
  it('「已存在」的字样 → **判成失败**（反例：ffmpeg 拒覆盖时**退出码是 0**）', () => {
    const stderr = [
      "File 'D:/out/landscape.mp4' already exists. Exiting.",
      'Error opening output file D:/out/landscape.mp4.',
    ].join('\n');
    expect(detectFfmpegFailure(stderr)).not.toBeNull();
  });

  it('「打不开输出文件」「转码失败」「输入不合法」→ **判成失败**', () => {
    expect(detectFfmpegFailure('Error opening output file out.mp4.')).not.toBeNull();
    expect(detectFfmpegFailure('Conversion failed!')).not.toBeNull();
    expect(detectFfmpegFailure('Invalid data found when processing input')).not.toBeNull();
  });

  it('**正常**的 stderr → **不许**判成失败（许可型）', () => {
    const stderr = [
      '  Stream #0:0 -> #0:0 (h264 (native) -> h264 (libx264))',
      'frame=  120 fps=0.0 q=-1.0 Lsize=     512kB time=00:00:04.00 bitrate=1048.6kbits/s speed=1.02x',
    ].join('\n');
    expect(detectFfmpegFailure(stderr)).toBeNull();
  });

  it('空 stderr → 没看出失败（许可型）', () => {
    expect(detectFfmpegFailure('')).toBeNull();
  });

  it('喂进致命字样 → **失败信号当场响**（不是等退出码）', async () => {
    const guard = createFfmpegFailureGuard();
    guard.observeStderr("File 'out.mp4' already exists. Exiting.\n");
    await expect(guard.failure).rejects.toThrow(/already exists|输出文件已存在/u);
  });

  it('失败信号**带上 stderr 尾巴**（报错正文要能查）', async () => {
    const guard = createFfmpegFailureGuard();
    guard.observeStderr('boom: something went wrong');
    guard.fail('子进程死了');
    await expect(guard.failure).rejects.toThrow(/子进程死了/u);
    expect(guard.stderr()).toContain('boom');
  });
});

describe('写 ffmpeg 的 stdin（审计 CC1 · P1 · 不许挂死）', () => {
  it('子进程**提前退出**（drain 永不到来）→ **当场失败**（不许挂死）', async () => {
    const guard = createFfmpegFailureGuard();
    const pending = writeWithBackpressure(
      new NeverDrainingSink(),
      new Uint8Array([1, 2, 3]),
      guard,
      60_000,
    );
    guard.fail('ffmpeg 的 stdin 提前断开');
    await expect(pending).rejects.toThrow(/stdin 提前断开/u);
  });

  it('背压**超时** → 当场失败（不许无限期挂着）', async () => {
    const guard = createFfmpegFailureGuard();
    await expect(
      writeWithBackpressure(new NeverDrainingSink(), new Uint8Array([1]), guard, 5),
    ).rejects.toThrow(/超时/u);
  });

  it('drain 到了 → 正常写完（许可型）', async () => {
    const guard = createFfmpegFailureGuard();
    const sink = new DrainingSink();
    const pending = writeWithBackpressure(sink, new Uint8Array([1]), guard, 60_000);
    sink.release();
    await expect(pending).resolves.toBeUndefined();
  });
});

describe('目录边界（审计 CC6 · P3 · 不许用前缀比较）', () => {
  const base = resolve('/srv/materials/abc');

  it('**目录里的文件** → 在目录里（许可型）', () => {
    expect(isInsideDirectory(base, resolve('/srv/materials/abc/package.json'))).toBe(true);
  });

  it('**兄弟目录同前缀** → **不在**目录里（审计方实测过的那条）', () => {
    expect(isInsideDirectory(base, resolve('/srv/materials/abc_secret/secret.txt'))).toBe(false);
  });

  it('**向上穿越** → 不在目录里', () => {
    expect(isInsideDirectory(base, resolve('/srv/materials/abc/../../etc/passwd'))).toBe(false);
  });

  it('**目录本身** → 不在目录里（那不是文件）', () => {
    expect(isInsideDirectory(base, base)).toBe(false);
  });

  it('**恰好叫** `..foo` 的子文件 → 在目录里（不许误伤）', () => {
    expect(isInsideDirectory(base, resolve('/srv/materials/abc/..foo'))).toBe(true);
  });
});

describe('导出驱动的源码级守门（审计 CC6 · P3）', () => {
  const source = readFileSync(RENDER_TS, 'utf8');

  it('**不许**再用前缀比较判目录边界', () => {
    expect(source).not.toContain('startsWith(materialDir)');
    expect(source).not.toContain('startsWith(buildDir)');
  });

  it('目录边界走**带分隔符**的判定', () => {
    expect(source).toContain('isInsideDirectory(materialDir, target)');
    expect(source).toContain('isInsideDirectory(buildDir, target)');
  });

  it('**失败不靠退出码判**（审计 CC1 · P1）', () => {
    expect(source).toContain('detectFfmpegFailure(');
    expect(source).toContain('guard.failure');
  });

  it('**子进程提前退出**当场判失败（stdin 的 error 事件）', () => {
    expect(source).toContain("child.stdin?.on('error'");
  });
});
