/**
 * **导出那一格的「失败判定」与「目录边界」**（实施计划 **§11** · 阶段 ⑧ ·
 * **审计 CC1 / CC6** · **判据收紧：CF2 · P3**）。
 *
 * ⚠️ **判据分型**：
 * · 「ffmpeg **拒覆盖却报退出码 0**」= **拒绝型**（致命字样**必须**判成失败）；
 * · 「子进程提前退出 → **不许挂死**」= **拒绝型**（当场失败）；
 * · 「**兄弟目录同前缀**不算在目录里」= **拒绝型**（审计 CC6 的核心判据）；
 * · 「**输出路径含致命字样**」= **许可型**（**成功**不许被判成失败 · 审计 **CF2**）。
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
  FatalStderrError,
  matchFatalStderrLine,
  resolveFfmpegFailure,
  writeWithBackpressure,
} from '../scripts/export/ffmpeg-guard';
import { isInsideDirectory } from '../scripts/export/safe-path';

const TOOL_WEB_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const RENDER_TS = resolve(TOOL_WEB_ROOT, 'scripts', 'export', 'render.ts');
const STATIC_SERVER_TS = resolve(TOOL_WEB_ROOT, 'scripts', 'export', 'static-server.ts');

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

  it('喂进致命字样 → **记下原因并发软信号**（**不抢裁决权** · 审计 CF2）', async () => {
    const guard = createFfmpegFailureGuard();
    guard.observeStderr("File 'out.mp4' already exists. Exiting.\n");
    expect(guard.fatalReason()).not.toBeNull();
    await expect(guard.fatalDetected).resolves.toMatch(/already exists|输出文件已存在/u);
  });

  it('失败信号**带上 stderr 尾巴**（报错正文要能查）', async () => {
    const guard = createFfmpegFailureGuard();
    guard.observeStderr('boom: something went wrong');
    guard.fail('子进程死了');
    await expect(guard.failure).rejects.toThrow(/子进程死了/u);
    expect(guard.stderr()).toContain('boom');
  });
});

describe('致命字样的判据（审计 CF2 · P3 · 行级锚定）', () => {
  it('**输出路径含 `already exists`** → **不许**判成失败（许可型 · 审计方指的那条缝）', () => {
    const stderr = [
      "Output #0, mp4, to 'D:/out/already exists.mp4':",
      '  Stream #0:0 -> #0:0 (h264 (native) -> h264 (libx264))',
      'frame=  120 fps=0.0 q=-1.0 Lsize=     512kB time=00:00:04.00 bitrate=1048.6kbits/s speed=1.02x',
    ].join('\n');
    expect(detectFfmpegFailure(stderr)).toBeNull();
  });

  it('**路径含 `Conversion failed` / `Permission denied`** → **不许**判成失败（许可型）', () => {
    expect(
      detectFfmpegFailure("Output #0, mp4, to 'D:/out/Conversion failed.mp4':"),
    ).toBeNull();
    expect(detectFfmpegFailure("note: the file Permission denied in cache")).toBeNull();
  });

  it('致命行 → **判成失败**（拒绝型 · 行级锚定）', () => {
    expect(matchFatalStderrLine("File 'out.mp4' already exists. Exiting.")).not.toBeNull();
    expect(matchFatalStderrLine('Error opening output file out.mp4.')).not.toBeNull();
    expect(matchFatalStderrLine('Conversion failed!')).not.toBeNull();
    expect(matchFatalStderrLine('Invalid data found when processing input')).not.toBeNull();
    expect(matchFatalStderrLine('Error opening output file out.mp4: Permission denied')).not.toBeNull();
    expect(matchFatalStderrLine('Error opening output file out.mp4: No space left on device')).not.toBeNull();
  });

  it('空行 / 普通行 → **不是**致命行（许可型）', () => {
    expect(matchFatalStderrLine('')).toBeNull();
    expect(matchFatalStderrLine('   ')).toBeNull();
    expect(matchFatalStderrLine('frame=  120 fps=0.0 q=-1.0')).toBeNull();
  });

  it('**跨 chunk** 的致命行 → 也认（流式不许漏）', () => {
    const guard = createFfmpegFailureGuard();
    guard.observeStderr("File 'out.mp4' already ex");
    expect(guard.fatalReason()).toBeNull();
    guard.observeStderr('ists. Exiting.\n');
    expect(guard.fatalReason()).not.toBeNull();
  });

  it('**半行还没结束** → 先不判（流式不许把半行当致命行）', () => {
    const guard = createFfmpegFailureGuard();
    guard.observeStderr("File 'out.mp4' already exists.");
    expect(guard.fatalReason()).toBeNull();
    guard.observeStderr(' Exiting.\n');
    expect(guard.fatalReason()).not.toBeNull();
  });
});

describe('收尾裁决（审计 CF2 · P3 · 退出码优先）', () => {
  const fatalStderr = "File 'out.mp4' already exists. Exiting.";

  it('**退出码非 0** → **走退出码那一路**（致命行不抢裁决权）', () => {
    const verdict = resolveFfmpegFailure(1, fatalStderr);
    expect(verdict?.kind).toBe('exit_code');
    expect(verdict?.kind === 'exit_code' ? verdict.exitCode : -1).toBe(1);
  });

  it('**退出码是 0** + 致命行 → **走致命行那一路**（ffmpeg 拒覆盖却报 0 的那一路）', () => {
    const verdict = resolveFfmpegFailure(0, fatalStderr);
    expect(verdict?.kind).toBe('fatal_stderr');
  });

  it('**退出码是 0** + 没有致命行 → **不判失败**（许可型）', () => {
    expect(resolveFfmpegFailure(0, 'frame= 120 fps=0.0')).toBeNull();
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

  it('**致命行出现** → 中止这一次的等待（不许往死管道里继续写 · 审计 CF2）', async () => {
    const guard = createFfmpegFailureGuard();
    const pending = writeWithBackpressure(
      new NeverDrainingSink(),
      new Uint8Array([1]),
      guard,
      60_000,
    );
    guard.observeStderr("File 'out.mp4' already exists. Exiting.\n");
    await expect(pending).rejects.toBeInstanceOf(FatalStderrError);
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

describe('导出驱动的源码级守门（审计 CC6 · P3 · CF2 · P3）', () => {
  const renderSource = readFileSync(RENDER_TS, 'utf8');
  const serverSource = readFileSync(STATIC_SERVER_TS, 'utf8');

  it('**不许**再用前缀比较判目录边界', () => {
    expect(serverSource).not.toContain('startsWith(materialDir)');
    expect(serverSource).not.toContain('startsWith(buildDir)');
    expect(renderSource).not.toContain('startsWith(materialDir)');
    expect(renderSource).not.toContain('startsWith(buildDir)');
  });

  it('目录边界走**带分隔符**的判定', () => {
    expect(serverSource).toContain('isInsideDirectory(materialDir, target)');
    expect(serverSource).toContain('isInsideDirectory(buildDir, target)');
  });

  it('**失败不靠退出码判**（审计 CC1 · P1）', () => {
    expect(renderSource).toContain('resolveFfmpegFailure(');
    expect(renderSource).toContain('guard.failure');
  });

  it('**收尾裁决先看退出码**（审计 CF2 · P3）', () => {
    expect(renderSource).toContain('resolveFfmpegFailure(code, guard.stderr())');
  });

  it('**子进程提前退出**当场判失败（stdin 的 error 事件）', () => {
    expect(renderSource).toContain("child.stdin?.on('error'");
  });

  it('**致命行 → 中止喂帧**（不许往死管道里继续写 · 审计 CF2）', () => {
    expect(renderSource).toContain('guard.fatalReason()');
    expect(renderSource).toContain('FatalStderrError');
  });

  it('**非法百分号编码**包了 `try/catch`（审计 CF6 · P3）', () => {
    expect(serverSource).toContain('decodeRequestPath(');
    expect(serverSource).toContain('catch {');
  });
});