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

import { FIXTURES_DIR, HARNESS_BUILD_DIR } from './paths.ts';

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
 * @returns 服务句柄
 */
export async function startHarnessServer(): Promise<HarnessServer> {
  const server: Server = createServer((req, res) => {
    const url = (req.url ?? '/').split('?')[0] ?? '/';
    let file: string | undefined;
    if (url.startsWith('/fixtures/')) {
      const relative = normalize(decodeURIComponent(url.slice('/fixtures'.length)));
      const target = join(FIXTURES_DIR, relative);
      if (target.startsWith(FIXTURES_DIR)) file = target;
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
