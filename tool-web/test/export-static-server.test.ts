/**
 * **导出用的静态服务**（实施计划 **§11** · 阶段 ⑧ · **审计 CF6 · P3**）。
 *
 * ⚠️ **判据分型**：
 * · 「**非法百分号编码** → **404**，进程**不许**崩」= **拒绝型**（必须判成 404）；
 * · 「**服务活着**（非法请求之后仍能正常出页）」= **许可型**（不许被非法请求带崩）。
 *
 * ⚠️ **为什么是真 HTTP 而不是源码级断言**：审计方实测 —— `decodeURIComponent` 抛的
 *   `URIError` 从**请求回调**里逃出去 → **整个驱动进程崩**（审计 **CF6 · P3**）。
 *   → 只有**真起一个服务、真发一个畸形请求**，才证得了「**返回 404 且进程还活着**」。
 */

import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { request } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { afterAll, beforeAll, describe, expect, it } from 'vitest';

import { decodeRequestPath, startServer } from '../scripts/export/static-server';

interface Response {
  readonly status: number;
  readonly body: string;
}

/**
 * **发一个**原始路径**的请求**（**不许**用 `fetch` —— 它会自己把 `%zz` 规范化掉）。
 *
 * @param port 端口
 * @param path 原始路径（**原样发出去**）
 * @returns 状态码与正文
 */
function get(port: number, path: string): Promise<Response> {
  return new Promise<Response>((done, fail) => {
    const req = request({ host: '127.0.0.1', port, path, method: 'GET' }, (res) => {
      const chunks: Buffer[] = [];
      res.on('data', (chunk: Buffer) => {
        chunks.push(chunk);
      });
      res.on('end', () => {
        done({ status: res.statusCode ?? 0, body: Buffer.concat(chunks).toString('utf8') });
      });
    });
    req.on('error', fail);
    req.end();
  });
}

describe('静态服务的请求路径（审计 CF6 · P3 · 非法百分号编码）', () => {
  let root = '';
  let port = 0;

  beforeAll(async () => {
    root = mkdtempSync(join(tmpdir(), 'dancetool-static-'));
    const buildDir = join(root, 'build');
    const materialDir = join(root, 'materials', 'abc');
    mkdirSync(buildDir, { recursive: true });
    mkdirSync(materialDir, { recursive: true });
    writeFileSync(join(buildDir, 'export.html'), '<!doctype html><title>export</title>', 'utf8');
    writeFileSync(join(materialDir, 'package.json'), '{"id":"abc"}', 'utf8');
    // ⚠️ **兄弟目录同前缀**（审计 **CC6 · P3** 的那条）：`abc` 与 `abc_secret`
    mkdirSync(join(root, 'materials', 'abc_secret'), { recursive: true });
    writeFileSync(join(root, 'materials', 'abc_secret', 'secret.json'), '{"secret":1}', 'utf8');
    const server = await startServer({ materialDir: join(root, 'materials', 'abc'), buildDir });
    port = Number(new URL(server.baseUrl).port);
  });

  afterAll(() => {
    rmSync(root, { recursive: true, force: true });
  });

  it('**正常路径** → 出页（许可型）', async () => {
    const response = await get(port, '/export.html');
    expect(response.status).toBe(200);
    expect(response.body).toContain('export');
  });

  it('**素材包** → 出文件（许可型）', async () => {
    const response = await get(port, '/material/abc/package.json');
    expect(response.status).toBe(200);
    expect(response.body).toContain('"id"');
  });

  it('`%zz`（非法百分号）→ **404**（拒绝型 · 进程不许崩）', async () => {
    const response = await get(port, '/%zz');
    expect(response.status).toBe(404);
  });

  it('`%` 结尾 → **404**（拒绝型）', async () => {
    const response = await get(port, '/%');
    expect(response.status).toBe(404);
  });

  it('`%E4%`（半个 UTF-8 序列）→ **404**（拒绝型）', async () => {
    const response = await get(port, '/%E4%');
    expect(response.status).toBe(404);
  });

  it('`%FF`（非法 UTF-8 字节）→ **404**（拒绝型）', async () => {
    const response = await get(port, '/%FF');
    expect(response.status).toBe(404);
  });

  it('**非法请求之后服务还活着**（许可型 · 进程不许崩）', async () => {
    await get(port, '/%zz');
    const response = await get(port, '/export.html');
    expect(response.status).toBe(200);
  });

  it('**编码过的向上穿越**（`%2e%2e`）→ **不许**送出 build 目录外的文件（拒绝型）', async () => {
    // ⚠️ **客户端会把裸的 `/../x` 自己规范化掉** → 那条**测不到服务端** → 用**编码**形式。
    // ⚠️ **秘密文件写在 build 目录的**外面**（`root/secret.txt`）→ 服务端**不许**送出它。
    writeFileSync(join(root, 'secret.txt'), 'TOP-SECRET', 'utf8');
    const response = await get(port, '/%2e%2e/secret.txt');
    expect(response.body).not.toContain('TOP-SECRET');
    expect(response.status).toBe(404);
  });

  it('**兄弟目录同前缀**的素材 id → **404**（拒绝型 · 审计 CC6）', async () => {
    // ⚠️ 素材分支把**第一段**当素材 id → `abc_secret` 这个 id 下没有那个文件 → 404。
    const response = await get(port, '/material/abc_secret/secret.json');
    expect(response.status).toBe(404);
  });
});

describe('请求路径的解码（纯函数 · 审计 CF6 · P3）', () => {
  it('正常路径 → 解出来', () => {
    expect(decodeRequestPath('/export.html')).toBe('/export.html');
    expect(decodeRequestPath('/')).toBe('/export.html');
  });

  it('非法百分号编码 → **undefined**（拒绝型 · 不许抛 `URIError`）', () => {
    expect(decodeRequestPath('/%zz')).toBeUndefined();
    expect(decodeRequestPath('/%')).toBeUndefined();
    expect(decodeRequestPath('/%E4%')).toBeUndefined();
    expect(decodeRequestPath('/%FF')).toBeUndefined();
  });
});