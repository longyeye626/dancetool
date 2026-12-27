// 跨层探针：拿**共享层的真解析器**（`@material/core` 的 `parseMaterial`）去读一个
// 组包产物 → 证明「组出来的包能被共享层读」不是一句口号。
//
// 用法：node --import <register-hooks.mjs> <本文件> <素材包目录>
// ⚠️ **不传 --experimental-strip-types**：node ≥ 22.18 默认开启类型剥离（第五十轮 AW3）。
// 输出：一行 JSON（成功 = { ok: true, ... }；失败 = { ok: false, error, errorName }）。
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

import { parseMaterial } from '../../../../packages/material/src/core/index.ts';

const dir = process.argv[2];
const result = { ok: false };

try {
  const pkg = JSON.parse(readFileSync(join(dir, 'package.json'), 'utf8'));
  const motion = {};
  const motionDir = join(dir, 'motion');
  for (const name of readdirSync(motionDir)) {
    const buffer = readFileSync(join(motionDir, name));
    motion[`motion/${name}`] = buffer.buffer.slice(
      buffer.byteOffset,
      buffer.byteOffset + buffer.byteLength,
    );
  }
  const material = parseMaterial(pkg, motion);
  result.ok = true;
  result.schemaVersion = material.schemaVersion;
  result.id = material.id;
  result.trackCount = material.tracks.length;
  result.warningCount = material.warnings.length;
} catch (error) {
  result.error = String(error && error.message ? error.message : error);
  result.errorName = String(
    error && error.constructor ? error.constructor.name : 'Error',
  );
}

process.stdout.write(JSON.stringify(result));
