/**
 * **产品端的构建配置**（Vite + React）。
 *
 * ⚠️ **只监听 127.0.0.1**（`AGENTS.md` R16：工具是私有生产工具；产品端本地调试同理）。
 *
 * ⚠️ **`/materials/**` 的本地素材目录**：v1 **不做 CDN**（`AGENTS.md` R21 · 公网后端须单独立项）
 *   → 产品端从**同源的素材目录**读包（`package.json` + `motion/*.bin`）。
 *   → 开发服务器把仓内的 fixture 目录映射到 `/materials/`（**只读、只暴露那一个目录**）。
 */
import { readFileSync } from 'node:fs';
import type { IncomingMessage, ServerResponse } from 'node:http';
import { dirname, join, normalize, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import react from '@vitejs/plugin-react';
import { defineConfig, type Plugin } from 'vite';

const WEB_DIR = dirname(fileURLToPath(import.meta.url));

/** 仓根（web/ 的上一级）。 */
const REPO_ROOT = resolve(WEB_DIR, '..');

/** 本地素材目录（开发时 = 仓内的 fixture 目录 —— 真实素材入库后指向它）。 */
const MATERIALS_DIR = join(REPO_ROOT, 'packages', 'material', 'fixtures');

/**
 * **把 `/materials/**` 映射到本地素材目录**（开发 / 预览服务器都用它）。
 *
 * @returns vite 插件
 */
function materialsPlugin(): Plugin {
  const serve = (
    req: IncomingMessage,
    res: ServerResponse,
    next: () => void,
  ): void => {
    const url = req.url ?? '';
    if (!url.startsWith('/materials/')) {
      next();
      return;
    }
    const relative = normalize(decodeURIComponent(url.slice('/materials'.length)));
    // ⚠️ **不许越出素材目录**（路径穿越）。
    const target = join(MATERIALS_DIR, relative);
    if (!target.startsWith(MATERIALS_DIR)) {
      res.statusCode = 403;
      res.end();
      return;
    }
    try {
      const body = readFileSync(target);
      res.setHeader(
        'Content-Type',
        target.endsWith('.json') ? 'application/json; charset=utf-8' : 'application/octet-stream',
      );
      res.end(body);
    } catch {
      res.statusCode = 404;
      res.end();
    }
  };

  return {
    name: 'dance:materials',
    configureServer(server) {
      server.middlewares.use(serve);
    },
    configurePreviewServer(server) {
      server.middlewares.use(serve);
    },
  };
}

export default defineConfig({
  plugins: [react(), materialsPlugin()],
  server: {
    host: '127.0.0.1',
    port: 5174,
    strictPort: true,
  },
});
