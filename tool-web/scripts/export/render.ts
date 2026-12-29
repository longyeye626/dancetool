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
import { createReadStream, existsSync, mkdirSync, statSync, writeFileSync } from 'node:fs';
import { createServer, type Server } from 'node:http';
import { extname, join, normalize, resolve } from 'node:path';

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
import { EXPORT_BUILD_DIR } from './paths.ts';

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
 * **猜一个 MIME 类型**（够用即可：html / js / css / json / bin / png / jpg）。
 *
 * @param file 文件名
 * @returns MIME 类型
 */
function mimeOf(file: string): string {
  switch (extname(file).toLowerCase()) {
    case '.html':
      return 'text/html; charset=utf-8';
    case '.js':
      return 'text/javascript; charset=utf-8';
    case '.css':
      return 'text/css; charset=utf-8';
    case '.json':
      return 'application/json; charset=utf-8';
    case '.png':
      return 'image/png';
    case '.jpg':
    case '.jpeg':
      return 'image/jpeg';
    default:
      return 'application/octet-stream';
  }
}

/**
 * **起一个静态服务**（导出页 + 这条素材的包）。
 *
 * ⚠️ **只监听 127.0.0.1**（R16：工具是私有生产工具）。
 * ⚠️ **素材目录不许越出**（路径穿越防护）。
 *
 * @param options 素材目录
 * @returns 服务句柄
 */
async function startServer(options: {
  readonly materialDir: string;
  readonly buildDir: string;
}): Promise<{ readonly baseUrl: string; readonly close: () => Promise<void> }> {
  const materialDir = resolve(options.materialDir);
  const buildDir = resolve(options.buildDir);
  const server: Server = createServer((req, res) => {
    const url = (req.url ?? '/').split('?')[0] ?? '/';
    let file: string | undefined;
    if (url.startsWith('/material/')) {
      const rest = url.slice('/material/'.length);
      const slash = rest.indexOf('/');
      const relative = normalize(slash >= 0 ? rest.slice(slash + 1) : '');
      const target = join(materialDir, relative);
      if (target.startsWith(materialDir)) file = target;
    } else {
      const relative = normalize(
        decodeURIComponent(url === '/' ? '/export.html' : url),
      );
      const target = join(buildDir, relative);
      if (target.startsWith(buildDir)) file = target;
    }
    if (file === undefined || !existsSync(file) || !statSync(file).isFile()) {
      res.statusCode = 404;
      res.end('not found');
      return;
    }
    res.setHeader('Content-Type', mimeOf(file));
    createReadStream(file).pipe(res);
  });

  await new Promise<void>((done) => {
    server.listen(0, '127.0.0.1', () => {
      done();
    });
  });
  const address = server.address();
  if (address === null || typeof address === 'string') {
    throw new Error('静态服务没有拿到端口');
  }
  return {
    baseUrl: `http://127.0.0.1:${address.port}`,
    close: () =>
      new Promise<void>((done, fail) => {
        server.close((error) => {
          if (error !== undefined && error !== null) fail(error);
          else done();
        });
      }),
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
 * **把一段字节写进子进程的 stdin**（**等背压**）。
 *
 * @param stream 子进程 stdin
 * @param chunk 字节
 */
async function writeToStream(
  stream: NodeJS.WritableStream & { write(chunk: Uint8Array): boolean },
  chunk: Uint8Array,
): Promise<void> {
  if (stream.write(chunk)) return;
  await new Promise<void>((done) => {
    stream.once('drain', () => {
      done();
    });
  });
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
  let stderr = '';
  child.stderr?.on('data', (chunk: Buffer) => {
    stderr += chunk.toString('utf8');
  });
  const finished = new Promise<number>((done) => {
    child.on('close', (code) => {
      done(code ?? -1);
    });
  });

  const indices = frameIndices(options.frameCount);
  for (const index of indices) {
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
    await writeToStream(child.stdin, bytes);
  }
  child.stdin.end();
  const code = await finished;
  if (code !== 0) {
    throw new Error(`ffmpeg 退出码 ${code}（${options.output}）：${stderr.slice(-800)}`);
  }
  return options.output;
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