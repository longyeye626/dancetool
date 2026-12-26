/**
 * **预览生成器**（T09 · 审计 **AF9** 的人工左右核对的**证据入口**）——
 * 用**无 WebGL 的路径**（`Player.getRenderPlan()` 的绘制指令）产出一张**可以直接打开**的 SVG。
 *
 * ⚠️ **为什么需要它**（审计 AF9 · P3）：
 *   「T09 出画后**立刻**做一次**人工左右核对**（拿 `v1-minimal` 假人偶 vs 一张
 *   「面朝相机抬右手」的参照图，确认**解剖学左手出现在画面右侧**）」——
 *   **必须在 T10 建基线之前**（基线会把错误手性固化；**镜像的基线照样是绿的**）。
 *   → 本脚本把**相机投影结果**画成图 → 人工**打开看一眼**就能确认。
 *
 * ⚠️ **它不是替代人工核对，而是让人工核对有据可查**：
 *   图里**同时**给出 `l_wrist` / `r_wrist` 的**屏幕坐标（像素）**与颜色标记。
 *
 * ⚠️ **确定性**：不读时钟、不用随机数 → 同一命令跑两次 → **逐字节一致**的 SVG。
 *
 * 用法（**从仓根**）：
 *   node packages/material/preview/make-preview.ts
 *   node packages/material/preview/make-preview.ts --fixture v1-minimal --frame 0 --out workspace/preview
 */
import { mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { THEME_COLORS } from '../src/core/presentation.ts';
import { readMaterial } from '../src/core/read.ts';
import type { CameraMode } from '../src/player/camera.ts';
import { createPlayer } from '../src/player/player.ts';
import type { RenderPlan } from '../src/player/render-plan.ts';
import { createViewState } from '../src/player/view-state.ts';

/** 仓根（由本文件的位置往上三级：preview → material → packages → 仓根）。 */
const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..', '..');

/** fixture 目录。 */
const FIXTURES_DIR = join(ROOT, 'packages', 'material', 'fixtures');

/** 默认视口（像素）。 */
const VIEWPORT = { width: 960, height: 540 };

/** 要出图的组合（**六种机位** + **镜像 / 非镜像**）。 */
const VARIANTS: readonly { camera: CameraMode; mirror: boolean }[] = [
  { camera: 'front', mirror: false },
  { camera: 'front', mirror: true },
  { camera: 'back', mirror: false },
  { camera: 'side', mirror: false },
  { camera: 'top', mirror: false },
  { camera: 'free', mirror: false },
  { camera: 'follow', mirror: false },
];

/**
 * 读一个 fixture（**包 + 运动数据**）。
 *
 * @param name fixture 名
 * @returns 运行时素材包
 */
function loadFixture(name: string): ReturnType<typeof readMaterial> {
  const dir = join(FIXTURES_DIR, name);
  const pkg = JSON.parse(readFileSync(join(dir, 'package.json'), 'utf8')) as unknown;
  const motion: Record<string, ArrayBuffer> = {};
  const motionDir = join(dir, 'motion');
  for (const file of readdirSync(motionDir)) {
    if (!file.endsWith('.bin')) continue;
    const buffer = readFileSync(join(motionDir, file));
    motion[`motion/${file}`] = buffer.buffer.slice(
      buffer.byteOffset,
      buffer.byteOffset + buffer.byteLength,
    );
  }
  return readMaterial(pkg, motion);
}

/**
 * 渲染计划 → SVG。
 *
 * @param plan 渲染计划
 * @param title 标题
 * @returns SVG 文本
 */
function planToSvg(plan: RenderPlan, title: string): string {
  const theme = THEME_COLORS.dark;
  const { width, height } = plan.viewport;
  const lines: string[] = [];
  lines.push(
    `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">`,
  );
  lines.push(`<rect width="${width}" height="${height}" fill="${theme.background}"/>`);
  for (const draw of plan.draws) {
    if (draw.kind === 'line') {
      lines.push(
        `<line x1="${draw.x1}" y1="${draw.y1}" x2="${draw.x2}" y2="${draw.y2}" ` +
          `stroke="${draw.color}" stroke-width="${draw.strokeWidthPx}" stroke-linecap="round"/>`,
      );
    } else if (draw.kind === 'disc') {
      lines.push(`<circle cx="${draw.x}" cy="${draw.y}" r="${draw.radiusPx}" fill="${draw.color}"/>`);
    } else {
      lines.push(
        `<ellipse cx="${draw.x}" cy="${draw.y}" rx="${draw.rxPx}" ry="${draw.ryPx}" fill="${draw.color}"/>`,
      );
    }
  }
  // 人工核对的**数字证据**：左手 / 右手的屏幕坐标。
  const left = plan.joints.find((joint) => joint.jointName === 'l_wrist');
  const right = plan.joints.find((joint) => joint.jointName === 'r_wrist');
  const label = theme.figure;
  lines.push(
    `<text x="16" y="28" fill="${label}" font-family="monospace" font-size="16">${title}</text>`,
  );
  lines.push(
    `<text x="16" y="50" fill="${label}" font-family="monospace" font-size="14">` +
      `l_wrist.x = ${left?.x.toFixed(2) ?? '?'} / r_wrist.x = ${right?.x.toFixed(2) ?? '?'} / ` +
      `l_wrist 在画面${left !== undefined && right !== undefined && left.x > right.x ? '右' : '左'}侧</text>`,
  );
  lines.push(
    `<text x="16" y="70" fill="${label}" font-family="monospace" font-size="14">` +
      `8 点方位 = ${plan.members[0]?.facingLabel ?? '?'} / facing = ${(plan.members[0]?.facing ?? 0).toFixed(3)} rad</text>`,
  );
  lines.push('</svg>');
  return lines.join('\n');
}

/**
 * 主流程。
 */
function main(): void {
  const args = process.argv.slice(2);
  const read = (flag: string, fallback: string): string => {
    const index = args.indexOf(flag);
    if (index < 0) return fallback;
    return args[index + 1] ?? fallback;
  };
  const fixture = read('--fixture', 'v1-minimal');
  const frame = Number(read('--frame', '0'));
  const outDir = resolve(ROOT, read('--out', 'workspace/preview'));

  const material = loadFixture(fixture);
  mkdirSync(outDir, { recursive: true });

  for (const variant of VARIANTS) {
    const viewState = createViewState({ mirror: variant.mirror, figure: 'both' });
    const player = createPlayer({
      material,
      viewState,
      view: { camera: variant.camera, aspect: '16:9' },
    });
    player.setRenderSize(VIEWPORT.width, VIEWPORT.height);
    player.renderAt(frame / material.choreo.fps);
    const plan = player.getRenderPlan();
    const title = `${fixture} · 相机 ${variant.camera} · ${variant.mirror ? '镜像' : '非镜像'} · 第 ${frame} 帧`;
    const file = join(outDir, `${fixture}-${variant.camera}${variant.mirror ? '-mirror' : ''}.svg`);
    writeFileSync(file, planToSvg(plan, title), 'utf8');
    const left = plan.joints.find((joint) => joint.jointName === 'l_wrist');
    const right = plan.joints.find((joint) => joint.jointName === 'r_wrist');
    console.log(
      `${file}  l_wrist.x=${left?.x.toFixed(2)}  r_wrist.x=${right?.x.toFixed(2)}  ` +
        `左手在画面${left !== undefined && right !== undefined && left.x > right.x ? '右' : '左'}侧`,
    );
    player.dispose();
  }
}

main();
