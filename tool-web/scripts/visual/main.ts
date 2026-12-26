/**
 * **视觉回归工具的入口**（Node 直接跑；类型剥离，无编译步骤）。
 *
 * 用法（**从仓根**）：
 *   node tool-web/scripts/visual/main.ts build
 *   node tool-web/scripts/visual/main.ts snapshot
 *   node tool-web/scripts/visual/main.ts compare --thresholds='{"visual":{...},"mirror":{...}}'
 *   node tool-web/scripts/visual/main.ts mirror-guard --thresholds='{"visual":{...},"mirror":{...}}'
 *
 * ⚠️ **阈值一律由调用方传入**（`scripts/check.mjs` 是**唯一**的阈值出处）→ 本工具**不带默认值**。
 */
import { readFileSync } from 'node:fs';

import { ensureHarnessBuild } from './build.ts';
import { runVisualRegression } from './compare.ts';
import { runMirrorGuard } from './mirror-guard.ts';
import { generateSnapshots } from './snapshot.ts';
import { parseThresholds } from './thresholds.ts';

/**
 * 读阈值参数。
 *
 * ⚠️ **两种给法**：`--thresholds-file=<路径>`（**推荐**：Windows 的命令行会把 JSON 里的
 *   双引号吃掉 → 直接传 JSON 会被解析坏）或 `--thresholds=<json>`（由 `spawn` 的参数数组传入时安全）。
 *
 * @param args 参数数组
 * @returns 阈值
 */
function readThresholds(args: readonly string[]): ReturnType<typeof parseThresholds> {
  const filePrefix = '--thresholds-file=';
  const file = args.find((arg) => arg.startsWith(filePrefix));
  if (file !== undefined) {
    return parseThresholds(readFileSync(file.slice(filePrefix.length), 'utf8'));
  }
  const prefix = '--thresholds=';
  const found = args.find((arg) => arg.startsWith(prefix));
  if (found === undefined) {
    throw new Error(
      '缺少参数 ' + filePrefix + '<路径>（阈值由 scripts/check.mjs 传入，本工具不带默认值）',
    );
  }
  return parseThresholds(found.slice(prefix.length));
}

/**
 * 主流程。
 */
async function main(): Promise<void> {
  const args = process.argv.slice(2);
  const command = args[0];
  if (command === undefined) {
    throw new Error('用法：main.ts <build|snapshot|compare|mirror-guard> [--thresholds=<json>]');
  }

  if (command === 'build') {
    const rebuilt = await ensureHarnessBuild();
    console.log(rebuilt ? '渲染页已构建。' : '渲染页构建产物命中缓存（源码未变）。');
    return;
  }

  if (command === 'snapshot') {
    const count = await generateSnapshots();
    console.log('已生成 ' + count + ' 张基线。');
    return;
  }

  if (command === 'compare') {
    const thresholds = readThresholds(args);
    const outcome = await runVisualRegression(thresholds.visual);
    for (const line of outcome.lines) console.log(line);
    console.log(outcome.ok ? 'RESULT: PASS' : 'RESULT: FAIL');
    process.exitCode = outcome.ok ? 0 : 1;
    return;
  }

  if (command === 'mirror-guard') {
    const thresholds = readThresholds(args);
    const outcome = await runMirrorGuard({
      thresholds: thresholds.mirror,
      fixture: 'v1-minimal',
      frame: 0,
      form: 'both',
      tier: 'mid',
      width: 640,
      height: 360,
      colorCamera: 'front',
      geometryCamera: 'side',
    });
    for (const line of outcome.lines) console.log(line);
    console.log(outcome.ok ? 'RESULT: PASS' : 'RESULT: FAIL');
    process.exitCode = outcome.ok ? 0 : 1;
    return;
  }

  throw new Error('未知子命令：' + command);
}

main().catch((error: unknown) => {
  console.error(String(error));
  process.exitCode = 2;
});