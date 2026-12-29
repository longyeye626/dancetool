import { readFileSync } from 'node:fs';
import type { IncomingMessage, ServerResponse } from 'node:http';
import { dirname, join, normalize, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import react from '@vitejs/plugin-react';
import { defineConfig, type Plugin } from 'vite';

const TOOL_WEB_DIR = dirname(fileURLToPath(import.meta.url));

/** 仓根（tool-web 的上一级）。 */
const REPO_ROOT = resolve(TOOL_WEB_DIR, '..');

/** fixture 目录（渲染页从这里取包与运动二进制）。 */
const FIXTURES_DIR = join(REPO_ROOT, 'packages', 'material', 'fixtures');

/**
 * **把 `/fixtures/**` 映射到仓内的 fixture 目录**（开发服务器与预览服务器都用它）。
 *
 * ⚠️ **为什么渲染页要能取到 fixture**：渲染页读的是**真实 fixture 的真实二进制**
 *   （不是假数据）→ 基线守的才是「真包 → 真画面」。
 *
 * ⚠️ **只读、且只暴露 fixture 目录**：工具只在本机跑（R16）→ 不做任何鉴权。
 *
 * @returns vite 插件
 */
function fixturesPlugin(): Plugin {
  const serve = (
    req: IncomingMessage,
    res: ServerResponse,
    next: () => void,
  ): void => {
    const url = req.url ?? '';
    if (!url.startsWith('/fixtures/')) {
      next();
      return;
    }
    const relative = normalize(decodeURIComponent(url.slice('/fixtures'.length)));
    // ⚠️ **不许越出 fixture 目录**（路径穿越）。
    const target = join(FIXTURES_DIR, relative);
    if (!target.startsWith(FIXTURES_DIR)) {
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
    name: 'dance:fixtures',
    configureServer(server) {
      server.middlewares.use(serve);
    },
    configurePreviewServer(server) {
      server.middlewares.use(serve);
    },
  };
}

/**
 * **把 `/harness` 重写到 `/harness.html`**（渲染页的入口）。
 *
 * ⚠️ 计划的验收口径是「打开 `/harness?fixture=v1-full`」→ 少一层路径转换就会 404。
 *
 * @returns vite 插件
 */
function harnessRoutePlugin(): Plugin {
  return {
    name: 'dance:harness-route',
    configureServer(server) {
      server.middlewares.use((req, _res, next) => {
        const url = req.url ?? '';
        if (url === '/harness' || url.startsWith('/harness?')) {
          req.url = `/harness.html${url.slice('/harness'.length)}`;
        }
        next();
      });
    },
  };
}

// 工具只在本机跑（AGENTS.md R16）：host 固定 127.0.0.1，不监听 0.0.0.0。
export default defineConfig({
  plugins: [react(), fixturesPlugin(), harnessRoutePlugin()],
  build: {
    rollupOptions: {
      // ⚠️ **渲染页与工具页一起构建**（渲染页是工具端的一部分：同一份 @material/player）。
      input: {
        main: join(TOOL_WEB_DIR, 'index.html'),
        harness: join(TOOL_WEB_DIR, 'harness.html'),
        // ⚠️ **导出页**（实施计划 §11 · 阶段 ⑧）：与工具页**共用同一个 @material/player**
        // → 导出与实时播放**必然一致**（R10）。
        export: join(TOOL_WEB_DIR, 'export.html'),
      },
    },
  },
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
  },
});
