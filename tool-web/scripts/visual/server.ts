/**
 * **渲染页的静态服务**（只服务构建产物 + fixture；**只监听 127.0.0.1**）。
 *
 * ⚠️ **只监听 127.0.0.1**（R16：工具是私有生产工具，不做公网部署）。
 *
 * ⚠️ **服务的是「构建产物 + 真实 fixture」** → 基线守的是**真包 → 真画面**。
 */
import { createReadStream, existsSync, statSync } from 'node:fs';
import { createServer, type Server } from 'node:http';
import { extname, join, normalize, resolve } from 'node:path';

import { FIXTURES_DIR, HARNESS_BUILD_DIR, WEB_BUILD_DIR } from './paths.ts';

/** 一个跑着的静态服务。 */
export interface HarnessServer {
  /** 基址（如 `http://127.0.0.1:53124`）。 */
  readonly baseUrl: string;
  /** 关掉服务。 */
  close: () => Promise<void>;
}

/**
 * 猜 MIME 类型（**够用即可**：只有 html / js / css / json / bin）。
 *
 * @param file 文件路径
 * @returns MIME 类型
 */
function mimeOf(file: string): string {
  switch (extname(file)) {
    case '.html':
      return 'text/html; charset=utf-8';
    case '.js':
      return 'text/javascript; charset=utf-8';
    case '.css':
      return 'text/css; charset=utf-8';
    case '.json':
      return 'application/json; charset=utf-8';
    default:
      return 'application/octet-stream';
  }
}

/**
 * 起一个静态服务。
 *
 * ⚠️ **fixtures 根可指定**（门禁 ⑫ 用它把「组好的包」喂给渲染页）：
 *   默认 = 仓内的 fixture 目录（门禁 ① / ⑪ 用它）；
 *   指定 = 门禁 ⑫ 的**临时素材目录**（`workspace/` 下 · 不入库）。
 *   → 渲染页**一个字都没改**（仍然按 `/fixtures/<名字>` 取包）。
 *
 * @param options 选项
 * @returns 服务句柄
 */
export async function startHarnessServer(options?: {
  readonly fixturesDir?: string;
}): Promise<HarnessServer> {
  // ⚠️ **必须 resolve 成绝对路径**：相对路径会被 join 归一成反斜杠 → 与下面的
  //    startsWith 判据（同一个常量）比不上 → 素材 404（实测踩过）。
  const fixturesDir = resolve(options?.fixturesDir ?? FIXTURES_DIR);
  const server: Server = createServer((req, res) => {
    const url = (req.url ?? '/').split('?')[0] ?? '/';
    let file: string | undefined;
    if (url.startsWith('/fixtures/')) {
      const relative = normalize(decodeURIComponent(url.slice('/fixtures'.length)));
      const target = join(fixturesDir, relative);
      if (target.startsWith(fixturesDir)) file = target;
    } else {
      const relative = normalize(decodeURIComponent(url === '/' ? '/harness.html' : url));
      const target = join(HARNESS_BUILD_DIR, relative);
      if (target.startsWith(HARNESS_BUILD_DIR)) file = target;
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
  const baseUrl = `http://127.0.0.1:${address.port}`;
  return {
    baseUrl,
    close: () =>
      new Promise<void>((done, fail) => {
        server.close((error) => {
          if (error !== undefined && error !== null) fail(error);
          else done();
        });
      }),
  };
}

/** 解析出根路径（供外部复用）。 */
export const SERVER_ROOT = resolve(HARNESS_BUILD_DIR);

/**
 * **产品端页面的静态服务**（只服务构建产物 + 真实 fixture；**只监听 127.0.0.1**）。
 *
 * ⚠️ **素材挂在 `/materials/`**（产品端的读包路径就是它 —— `web/src/material/load.ts` 的
 *   `base` 参数默认 `/materials`）→ 与工具端的 `/fixtures/` **刻意不同**：
 *   两端**读的是同一批字节**（同一个 fixture 目录），但**走各自的 URL 口径**。
 *
 * ⚠️ **只监听 127.0.0.1**（R16）。
 *
 * @returns 服务句柄
 */
export async function startProductServer(): Promise<HarnessServer> {
  const buildDir = resolve(WEB_BUILD_DIR);
  const materialsDir = resolve(FIXTURES_DIR);
  const server: Server = createServer((req, res) => {
    const url = (req.url ?? '/').split('?')[0] ?? '/';
    let file: string | undefined;
    if (url.startsWith('/materials/')) {
      const relative = normalize(decodeURIComponent(url.slice('/materials'.length)));
      const target = join(materialsDir, relative);
      if (target.startsWith(materialsDir)) file = target;
    } else {
      const relative = normalize(decodeURIComponent(url === '/' ? '/index.html' : url));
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
    throw new Error('产品端静态服务没有拿到端口');
  }
  const baseUrl = `http://127.0.0.1:${address.port}`;
  return {
    baseUrl,
    close: () =>
      new Promise<void>((done, fail) => {
        server.close((error) => {
          if (error !== undefined && error !== null) fail(error);
          else done();
        });
      }),
  };
}

