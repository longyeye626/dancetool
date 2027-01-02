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
import { runMirrorGuardReal } from './mirror-guard-real.ts';
import { runCrossHostParity } from './parity.ts';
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
 * 读一个 `--前缀=值` 形式的参数（**缺了就报错** —— 不许默默用默认值）。
 *
 * @param args 参数数组
 * @param prefix 前缀（含 `=`）
 * @returns 参数值
 */
function readArg(args: readonly string[], prefix: string): string {
  const found = args.find((arg) => arg.startsWith(prefix));
  if (found === undefined) {
    throw new Error('缺少参数 ' + prefix + '<值>');
  }
  return found.slice(prefix.length);
}

/**
 * 主流程。
 */
async function main(): Promise<void> {
  const args = process.argv.slice(2);
  const command = args[0];
  if (command === undefined) {
    throw new Error(
      '用法：main.ts <build|snapshot|compare|mirror-guard|mirror-guard-real|parity> [--thresholds=<json>]',
    );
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
      // ⚠️ **取证形态 = 默认的 `silhouette`（不透明）**（第三十八轮 · 审计 **AK1** 的连带影响）：
      //   `both` 现在是**半透明**（onion-skin）→ **半透明混合**会让「红色像素总量相等」这条判据
      //   对**栅格化 / 明暗**的细微差异**过度敏感**（实测镜像前后的红像素差 **1135 个（18%）**，
      //   而不透明形态下只有 **93 个（1.5%）**，在 3% 容差内）。
      //   → 颜色证据必须在**不透明**形态上取证（**阈值一个字未动**）；
      //   几何证据仍用 `side` 机位（**左右不对称** → 证据非空洞），与形态无关。
      form: 'silhouette',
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

  if (command === 'mirror-guard-real') {
    const thresholds = readThresholds(args);
    const outcome = await runMirrorGuardReal({
      thresholds: thresholds.mirrorReal,
      fixturesDir: readArg(args, '--fixtures-dir='),
      fixture: readArg(args, '--fixture='),
      profilePath: readArg(args, '--profile='),
      guardFrame: Number(readArg(args, '--guard-frame=')),
      // 机位 / 形态 / 档位 / 尺寸与门禁 ⑪ 同口径（**front** = 正对镜头 → 解剖学左在画面右侧）。
      camera: 'front',
      form: 'silhouette',
      tier: 'mid',
      width: 640,
      height: 360,
    });
    for (const line of outcome.lines) console.log(line);
    console.log(outcome.ok ? 'RESULT: PASS' : 'RESULT: FAIL');
    process.exitCode = outcome.ok ? 0 : 1;
    return;
  }

  if (command === 'parity') {
    const thresholds = readThresholds(args);
    const outcome = await runCrossHostParity(thresholds.visual);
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