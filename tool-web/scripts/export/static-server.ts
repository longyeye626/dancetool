/**
 * **导出用的静态服务**（导出页 + 这一条素材的包）—— **只监听 127.0.0.1**（R16）。
 *
 * ⚠️ **为什么要单独一个模块**：导出驱动 `render.ts` **一 import 就会跑 `main()`**
 *   → 单元测试**没法**直接起服务 → 守门用例（审计 **CF6 · P3**）只能写成「源码级断言」，
 *   **证伪不了**「非法百分号编码 → 404 且进程不崩」。
 * → 服务本体放这里（**无副作用**）→ 测试可以**真起一个服务**、**真发请求**。
 *
 * ⚠️ **素材目录不许越出**（路径穿越防护 · 审计 **CC6 · P3**）：
 *   目录边界按【**路径段**】判（`isInsideDirectory`）→ 「**兄弟目录同前缀**」不放行。
 *
 * ⚠️ **非法百分号编码**（审计 **CF6 · P3**）：`decodeURIComponent` 遇到 `%zz` / `%` 结尾 /
 *   半个 UTF-8 序列会抛 `URIError` → 若从**请求回调**里逃出去 → **整个驱动进程崩**
 *   → 现在**包一层 `try/catch`** → 非法路径按 **404** 处理（进程**不许**崩）。
 */

import { createReadStream, existsSync, statSync } from 'node:fs';
import { createServer, type Server } from 'node:http';
import { extname, join, normalize, resolve } from 'node:path';

import { isInsideDirectory } from './safe-path.ts';

/**
 * **猜一个 MIME 类型**（够用即可：html / js / css / json / bin / png / jpg）。
 *
 * @param file 文件名
 * @returns MIME 类型
 */
export function mimeOf(file: string): string {
  switch (extname(file).toLowerCase()) {
    case '.html':
      return 'text/html; charset=utf-8';
    case '.js':
      return 'text/javascript; charset=utf-8';
    case '.css':
      return 'text/css; charset=utf-8';
    case '.json':
      return 'application/json; charset=utf-8';
    case '.bin':
      return 'application/octet-stream';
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
 * **把请求的 URL 路径解成相对路径**（**纯函数** · 审计 **CF6 · P3**）。
 *
 * ⚠️ **非法百分号编码**（`%zz` / `%` 结尾 / 半个 UTF-8 序列）→ `decodeURIComponent` 抛 `URIError`
 *   → 从**请求回调**里逃出去 → **整个驱动进程崩**（审计方实测）→ 这里返回 `undefined`。
 *
 * @param url 请求的 URL 路径（**不含** query）
 * @returns 相对路径（`undefined` = **非法编码** → 按 **404** 处理）
 */
export function decodeRequestPath(url: string): string | undefined {
  try {
    return decodeURIComponent(url === '/' ? '/export.html' : url);
  } catch {
    return undefined;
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
export async function startServer(options: {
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
      // ⚠️ **目录边界按【路径段】判**（审计 **CC6 · P3**）：前缀比较会把
      //   「**兄弟目录同前缀**」（`.../abc` 与 `.../abc_secret`）**放行**
      //   → 目录穿越防护**形同虚设**（审计方实测：兄弟同前缀 → 200 且送出了文件内容）。
      if (isInsideDirectory(materialDir, target)) file = target;
    } else {
      // ⚠️ **非法百分号编码** → **404**（进程不许崩 · 审计 **CF6 · P3**）
      const decoded = decodeRequestPath(url);
      if (decoded !== undefined) {
        const relative = normalize(decoded);
        const target = join(buildDir, relative);
        // ⚠️ **同上**（审计 **CC6 · P3**）：build 目录也按【路径段】判边界。
        if (isInsideDirectory(buildDir, target)) file = target;
      }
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