/**
 * **导出驱动**（实施计划 **§11** · 阶段 ⑧）—— **Playwright 驱动共享渲染器** → ffmpeg。
 *
 * ⚠️ **红线（R10 / `AGENTS.md` §7.2）**：**不许**另写一套离屏渲染
 * → 本脚本**只做三件事**：① 起静态服务 → ② 开浏览器按帧驱动 `renderAt` → ③ 喂 ffmpeg。
 *   **画面由 `@material/player` 出**（导出页里）→ 导出与实时播放**必然一致**。
 *
 * ⚠️ **「画」与「读」在同一个 rAF 回调里**（§11.2）：由**导出页**保证
 *   （`src/export/main.ts` 的 `renderFrame`）→ 本脚本**只调**它。
 *
 * ⚠️ **帧循环的上界是开区间**（§11.2）：`frameIndices(frameCount)` → `0 … frameCount-1`
 *   → **不多渲一帧**。
 *
 * ⚠️ **ffmpeg 参数逐字按 §11.2**（含 `-an` 与 bt709）：由 `src/export/plan.ts` 的
 *   `buildFfmpegArgs` 产出（**页与驱动共用同一份**）。
 */
import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

import { chromium, type Browser, type Page } from 'playwright-core';

import {
  buildFfmpegArgs,
  EXPORT_ASPECTS,
  EXPORT_ASPECT_ORDER,
  frameIndices,
  frameTime,
} from '../../src/export/plan.ts';
import type { ExportBridge } from '../../src/export/bridge.ts';

import { BROWSER_ARGS, edgeTriedPaths, findEdge } from '../visual/paths.ts';

import { ensureExportBuild } from './build.ts';
import {
  createFfmpegFailureGuard,
  FatalStderrError,
  type FfmpegFailureGuard,
  type FfmpegFailureVerdict,
  resolveFfmpegFailure,
  writeWithBackpressure,
} from './ffmpeg-guard.ts';
import { EXPORT_BUILD_DIR } from './paths.ts';
import { startServer } from './static-server.ts';

/** 驱动的入参。 */
interface DriverOptions {
  /** 素材 id。 */
  readonly materialId: string;
  /** 工作区根（`workspace/`）。 */
  readonly workspaceRoot: string;
  /** 产物目录（`staging/<material_id>/`）。 */
  readonly outDir: string;
  /** ffmpeg 可执行文件。 */
  readonly ffmpeg: string;
}

/**
 * **解析命令行**（`--key value` 形态）。
 *
 * @param argv 参数数组
 * @returns 入参
 */
function parseArgs(argv: readonly string[]): DriverOptions {
  const map = new Map<string, string>();
  for (let index = 0; index < argv.length; index += 1) {
    const token = argv[index];
    if (token === undefined || !token.startsWith('--')) continue;
    const value = argv[index + 1];
    if (value === undefined) continue;
    map.set(token.slice(2), value);
    index += 1;
  }
  const materialId = map.get('material');
  const workspaceRoot = map.get('workspace');
  if (materialId === undefined || workspaceRoot === undefined || workspaceRoot === '') {
    throw new Error('用法：render.ts --material <id> --workspace <根> [--out <目录>] [--ffmpeg <路径>]');
  }
  const root = resolve(workspaceRoot);
  return {
    materialId,
    workspaceRoot: root,
    outDir: resolve(map.get('out') ?? join(root, 'staging', materialId)),
    ffmpeg: map.get('ffmpeg') ?? 'ffmpeg',
  };
}

/**
 * **等导出页就绪**（**等信号**，不靠固定 sleep）。
 *
 * @param page 页面
 * @returns 导出桥
 */
async function waitForReady(page: Page): Promise<ExportBridge> {
  await page.waitForSelector('body[data-export-ready="1"], body[data-export-error="1"]', {
    timeout: 120000,
  });
  const failed = await page.evaluate(
    () => document.body.dataset.exportError === '1',
  );
  if (failed) {
    const message = await page.evaluate(() => document.body.textContent ?? '');
    throw new Error(`导出页报错：${message}`);
  }
  const bridge = await page.evaluate(() => {
    const found = (window as unknown as { __export?: ExportBridge }).__export;
    return found === undefined ? null : { frameCount: found.frameCount, fps: found.fps };
  });
  if (bridge === null) throw new Error('导出页没有暴露 window.__export');
  return { ...bridge, ready: true } as ExportBridge;
}

/**
 * **把一段字节写进子进程的 stdin**（**等背压** · **感知子进程提前退出**）。
 *
 * ⚠️ **为什么不能只等 `drain`**（审计 **CC1 · P1**）：子进程**已经死掉**时
 *   `drain` **永不到来** → 驱动**挂死** → 占住导出队列。
 * → 判据交给 `writeWithBackpressure`（**drain / 失败信号 / 背压超时** 三路竞速）。
 *
 * @param stream 子进程 stdin
 * @param chunk 字节
 * @param guard 失败信号（子进程提前退出时由它**当场**判失败）
 */
async function writeToStream(
  stream: NodeJS.WritableStream & { write(chunk: Uint8Array): boolean },
  chunk: Uint8Array,
  guard: FfmpegFailureGuard,
): Promise<void> {
  await writeWithBackpressure(stream, chunk, guard);
}

/**
 * **渲一个版本**（逐帧 → ffmpeg stdin）。
 *
 * @param options 参数
 * @returns 写出的文件
 */
async function renderAspect(options: {
  readonly page: Page;
  readonly ffmpeg: string;
  readonly output: string;
  readonly width: number;
  readonly height: number;
  readonly fps: number;
  readonly frameCount: number;
}): Promise<string> {
  const args = buildFfmpegArgs({
    output: options.output,
    width: options.width,
    height: options.height,
    fps: options.fps,
  });
  const child = spawn(options.ffmpeg, args, { stdio: ['pipe', 'ignore', 'pipe'] });
  // ⚠️ **失败信号**（审计 **CC1 · P1**）：ffmpeg **拒覆盖已存在的输出文件**时
  //   stderr 打印 `already exists. Exiting.` **却报告退出码 0**
  //   → 失败**不许只靠退出码判**（那一条在「重导出」这条路径上**没有牙**）。
  const guard = createFfmpegFailureGuard();
  child.stderr?.on('data', (chunk: Buffer) => {
    guard.observeStderr(chunk.toString('utf8'));
  });
  // ⚠️ **子进程提前退出** → 往**已经死掉**的管道写 → EPIPE → **当场失败**（不许挂死）。
  child.stdin?.on('error', (error: Error) => {
    // ⚠️ **致命行已经记下** → 这次 EPIPE 是**后果**不是根因 → **不抢裁决权**（审计 **CF2 · P3**）
    if (guard.fatalReason() !== null) return;
    guard.fail(`ffmpeg 的 stdin 提前断开（${options.output}）：${error.message}`);
  });
  const finished = new Promise<number>((done) => {
    child.on('close', (code) => {
      done(code ?? -1);
      // ⚠️ **非零退出**同样算失败（与 stderr 判据**并列**，不是替代）。
      if (code !== null && code !== 0) {
        guard.fail(`ffmpeg 退出码 ${code}（${options.output}）`);
      }
    });
  });

  const indices = frameIndices(options.frameCount);
  try {
    for (const index of indices) {
      // ⚠️ **致命行已出现** → **不再喂帧**（子进程自己已经报错了）→ 交给**退出码**裁决（审计 **CF2 · P3**）
      if (guard.fatalReason() !== null) break;
      const t = frameTime(index, options.fps);
      const base64 = await options.page.evaluate(
        (time: number) => {
          const bridge = (window as unknown as { __export?: ExportBridge }).__export;
          if (bridge === undefined) throw new Error('导出页没有暴露 window.__export');
          return bridge.renderFrame(time);
        },
        t,
      );
      const bytes = Buffer.from(base64, 'base64');
      const expected = options.width * options.height * 4;
      if (bytes.length !== expected) {
        throw new Error(
          `第 ${index} 帧的像素长度不对：期望 ${expected} 字节，实得 ${bytes.length} 字节`,
        );
      }
      try {
        await writeToStream(child.stdin, bytes, guard);
      } catch (error) {
        // ⚠️ **致命行**（软信号）→ **中止喂帧** → **不抢裁决权**（审计 **CF2 · P3**）
        if (error instanceof FatalStderrError) break;
        throw error;
      }
    }
    child.stdin.end();
    // ⚠️ **失败信号与退出码**竞速 → 子进程死了就**当场**失败（**不许挂死**）。
    const code = await Promise.race([finished, guard.failure]);
    // ⚠️ **失败不靠退出码判**（审计 **CC1 · P1**）：stderr 里的致命字样**当场**判失败
    //   （ffmpeg 拒覆盖时**退出码是 0** → 只看退出码**抓不到**）。
    // ⚠️ **收尾裁决：退出码优先**（审计 **CF2 · P3**）
    //   → **退出码非 0 → 走退出码那一路**（致命行**不抢**裁决权）；
    //   → **只有退出码是 0**（ffmpeg 拒覆盖却报 0 的那一路）才去看致命行。
    const verdict = resolveFfmpegFailure(code, guard.stderr());
    if (verdict !== null) {
      throw new Error(formatFfmpegFailure(verdict, options.output, guard.stderrTail()));
    }
  } catch (error) {
    // ⚠️ **失败时把子进程收掉**（不许它拿着管道继续挂着占住机器）。
    child.kill();
    throw error;
  }
  return options.output;
}

/**
 * **把裁决结果写成报错正文**（**纯函数**）。
 *
 * @param verdict 裁决结果
 * @param output 产物路径
 * @param stderrTail stderr 尾部
 * @returns 报错正文
 */
function formatFfmpegFailure(
  verdict: FfmpegFailureVerdict,
  output: string,
  stderrTail: string,
): string {
  if (verdict.kind === 'exit_code') {
    return `ffmpeg 退出码 ${verdict.exitCode}（${output}）：${stderrTail}`;
  }
  return `ffmpeg 失败：${verdict.reason}（${output}）：${stderrTail}`;
}

/**
 * **把 data URL 解成字节**。
 *
 * @param dataUrl data URL
 * @returns 字节
 */
function decodeDataUrl(dataUrl: string): Buffer {
  const comma = dataUrl.indexOf(',');
  if (comma < 0) throw new Error('data URL 格式不对（没有逗号）');
  return Buffer.from(dataUrl.slice(comma + 1), 'base64');
}

/**
 * **主流程**。
 */
async function main(): Promise<void> {
  const options = parseArgs(process.argv.slice(2));
  const materialDir = join(options.workspaceRoot, 'materials', options.materialId);
  if (!existsSync(materialDir)) {
    throw new Error(`素材目录不存在：${materialDir}`);
  }
  mkdirSync(options.outDir, { recursive: true });

  await ensureExportBuild();
  const server = await startServer({ materialDir, buildDir: EXPORT_BUILD_DIR });
  const executable = findEdge();
  if (executable === undefined) {
    throw new Error(
      `找不到可用的本机浏览器（已试：${edgeTriedPaths().join('、')}）—— 导出需要浏览器出画`,
    );
  }
  const browser: Browser = await chromium.launch({
    executablePath: executable,
    headless: true,
    args: [...BROWSER_ARGS],
  });

  try {
    const produced: string[] = [];
    let firstPage: Page | undefined;
    for (const aspect of EXPORT_ASPECT_ORDER) {
      const spec = EXPORT_ASPECTS[aspect];
      const page = await browser.newPage();
      const query = new URLSearchParams({
        material: options.materialId,
        aspect,
        width: String(spec.width),
        height: String(spec.height),
      });
      await page.setViewportSize({ width: spec.width, height: spec.height });
      await page.goto(`${server.baseUrl}/export.html?${query.toString()}`, {
        waitUntil: 'load',
      });
      const bridge = await waitForReady(page);
      const output = join(options.outDir, spec.video);
      await renderAspect({
        page,
        ffmpeg: options.ffmpeg,
        output,
        width: spec.width,
        height: spec.height,
        fps: bridge.fps,
        frameCount: bridge.frameCount,
      });
      produced.push(output);
      if (firstPage === undefined) firstPage = page;
      else await page.close();
    }

    if (firstPage === undefined) throw new Error('没有渲染出任何版本');
    // ⚠️ **队形图**（§11.4）：**共享层的 `drawFormation`**（导出页里调用）→ R10 的第二个消费者。
    const formationUrl = await firstPage.evaluate(() => {
      const bridge = (window as unknown as { __export?: ExportBridge }).__export;
      if (bridge === undefined) throw new Error('导出页没有暴露 window.__export');
      return bridge.formationDataUrl(0);
    });
    const formationPath = join(options.outDir, 'formation.png');
    writeFileSync(formationPath, decodeDataUrl(formationUrl));
    produced.push(formationPath);

    // ⚠️ **封面**（§11.4）：帧号由导出页按同一份口径挑（point part 优先）。
    const coverFrame = await firstPage.evaluate(() => {
      const bridge = (window as unknown as { __export?: ExportBridge }).__export;
      if (bridge === undefined) throw new Error('导出页没有暴露 window.__export');
      return bridge.coverFrame();
    });
    const coverUrl = await firstPage.evaluate((frame: number) => {
      const bridge = (window as unknown as { __export?: ExportBridge }).__export;
      if (bridge === undefined) throw new Error('导出页没有暴露 window.__export');
      return bridge.coverDataUrl(frame);
    }, coverFrame ?? 0);
    const coverPath = join(options.outDir, 'cover.jpg');
    writeFileSync(coverPath, decodeDataUrl(coverUrl));
    produced.push(coverPath);

    process.stdout.write(`${JSON.stringify({ produced, coverFrame })}\n`);
  } finally {
    await browser.close();
    await server.close();
  }
}

void main().catch((error: unknown) => {
  console.error('[export] 导出失败', error);
  process.exitCode = 1;
});