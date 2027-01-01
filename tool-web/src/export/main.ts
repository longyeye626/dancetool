/**
 * **导出页**（实施计划 **§11** · 阶段 ⑧）—— **按帧驱动**共享渲染器。
 *
 * ⚠️ **红线（R10 / `AGENTS.md` §7.2）**：**出画必须走共享渲染器**
 * （`@material/player` 的 `renderAt`）→ **不许**另写一套离屏渲染
 * → 因为 `renderAt` 是**纯函数**（R9）→ 导出与实时播放**必然一致**。
 *
 * ⚠️ **「画」与「读」必须在同一个 rAF 回调里**（§11.2）：
 *   默认 WebGL 上下文（`preserveDrawingBuffer: false`）的 drawing buffer
 *   **在合成后即被清空** → 把 `readPixels` 推到**下一个** rAF 回调
 *   = 中间隔了一次合成 → 读到**空缓冲** → **黑屏视频**（且**不报错**）。
 *   → 本文件里 `renderAt` 与 `readPixels` **在同一个回调里**（见 `renderFrame`）。
 *
 * ⚠️ **只烧画面（R15）**：8 拍标记 / 招牌动作高亮 / 低置信度高亮 / 队形图 /
 *   段落名 **一律不烧** → 本页**不挂任何 Overlay**、**不开**置信度高亮。
 *
 * ⚠️ **不许读时钟**（`AGENTS.md` §9）：动画状态**全部由 `t` 推导**
 * → 本文件**没有** `Date.now()` / `performance.now()` / `Math.random()`。
 *
 * ⚠️ **不许持久化**（`AGENTS.md` §4）：本页**不写** localStorage / IndexedDB。
 */
import { readMaterial, type Material } from '@material/material/core/model';
import {
  createPlayer,
  createViewState,
  drawFormation,
  type FormationEvent,
  type FormationMember,
  type FormationRootTrack,
} from '@material/material/player';

import { resolveFormationThemePresentation } from '../editor/formationTheme';

import { buildCoverCandidates, pickCoverFrame } from './cover-metrics';
import { parseExportParams } from './params';
import { flipRowsVertically, toBase64 } from './pixels';

import type { ExportBridge } from './bridge';

/** **队形图的画布边长**（**正方形** → 舞台比例不失真 · 与工具台一致）。 */
const FORMATION_SIZE = 1024;

/**
 * 从**未经信任**的包 JSON 里取出运动数据的相对路径（去重、保序）。
 *
 * @param pkg 包 JSON（未经信任）
 * @returns 相对路径列表
 */
function collectMotionPaths(pkg: unknown): string[] {
  const paths: string[] = [];
  if (typeof pkg !== 'object' || pkg === null) return paths;
  const choreo = (pkg as { choreo?: unknown }).choreo;
  if (typeof choreo !== 'object' || choreo === null) return paths;
  const tracks = (choreo as { tracks?: unknown }).tracks;
  if (!Array.isArray(tracks)) return paths;
  for (const track of tracks) {
    if (typeof track !== 'object' || track === null) continue;
    const data = (track as { data?: unknown }).data;
    if (typeof data !== 'string' || data === '') continue;
    if (!paths.includes(data)) paths.push(data);
  }
  return paths;
}

/**
 * **读一条真实素材**（包 + 运动二进制）→ 运行时素材包。
 *
 * ⚠️ **必须走 `readMaterial`**（共享层的读包路径：版本分派 + 12 条硬校验 + 轨长校验）
 * → 渲染页**不得**自己解析包。
 *
 * @param root 静态服务上的素材根（`/material`）
 * @returns 运行时素材包
 */
async function loadMaterial(root: string): Promise<Material> {
  const response = await fetch(`${root}/package.json`);
  if (!response.ok) {
    throw new Error(`读不到素材包：${root}/package.json（HTTP ${response.status}）`);
  }
  const pkg: unknown = await response.json();
  const motion: Record<string, ArrayBuffer> = {};
  for (const path of collectMotionPaths(pkg)) {
    const binary = await fetch(`${root}/${path}`);
    if (!binary.ok) {
      throw new Error(`读不到运动数据：${root}/${path}（HTTP ${binary.status}）`);
    }
    motion[path] = await binary.arrayBuffer();
  }
  return readMaterial(pkg, motion);
}

/**
 * **队形图的参数**（成员 / 走位轨 / 变化点）—— **从包推导**。
 *
 * ⚠️ **走位是逐帧的**（root 轨的 `x` / `z` + `facing`）→ 折线的关键点 = 每一帧。
 *
 * @param material 运行时素材包
 * @returns 三个参数
 */
function formationInputs(material: Material): {
  readonly members: readonly FormationMember[];
  readonly rootTracks: readonly FormationRootTrack[];
  readonly formationEvents: readonly FormationEvent[];
} {
  const fps = material.choreo.fps;
  const labels = new Map<string, string>();
  for (const member of material.choreo.members ?? []) {
    if (member.name !== undefined) labels.set(member.member_id, member.name);
  }
  const members: FormationMember[] = [];
  const rootTracks: FormationRootTrack[] = [];
  for (const track of material.choreo.tracks) {
    const label = labels.get(track.memberId);
    members.push({ memberId: track.memberId, ...(label === undefined ? {} : { label }) });
    const points = [];
    for (let frame = 0; frame < track.frameCount; frame += 1) {
      const globalFrame = track.startIndex + frame;
      const root = track.getRoot(globalFrame);
      points.push({
        time: globalFrame / fps,
        x: root.x,
        z: root.z,
        facing: track.getFacing(globalFrame),
      });
    }
    rootTracks.push({ memberId: track.memberId, points });
  }
  const formationEvents: FormationEvent[] = (material.choreo.formation_events ?? []).map((event) => ({
    time: event.t,
    ...(event.note === undefined ? {} : { note: event.note }),
  }));
  return { members, rootTracks, formationEvents };
}

/**
 * **主流程**。
 */
async function main(): Promise<void> {
  const params = parseExportParams(window.location.search);
  const stage = document.getElementById('stage');
  if (stage === null) throw new Error('找不到 #stage 挂载点（export.html）');

  const material = await loadMaterial(params.materialRoot);
  // ⚠️ **不挂 Overlay、不开置信度高亮**（R15：视频里**只烧画面**）。
  const viewState = createViewState({ mirror: false, confidenceHighlight: false });
  const player = createPlayer({
    material,
    viewState,
    deviceTier: 'high',
    view: { camera: 'front', aspect: params.aspect, framing: 'auto' },
    container: stage,
  });
  player.setRenderSize(params.width, params.height);
  const canvas = player.getCanvas();
  canvas.style.width = `${params.width}px`;
  canvas.style.height = `${params.height}px`;

  const fps = material.choreo.fps;
  const frameCount = material.choreo.frame_count;
  const formation = formationInputs(material);
  // ⚠️ **呈现参数与底色与工具台同一份推导**（`resolveFormationThemePresentation()`）
  // → 「同一函数、同一参数」→ 队形图**视觉一致**（R10 的第二个消费者）。
  // ⚠️ **底色不透明**（审计 **CB2 · P3**）：`formation.png` 原本**透明底**
  //   → 落到白底上时近白前景**整体消失**（1.21:1 · 审计方实测）→ 现在**烤进**底色。
  const formationTheme = resolveFormationThemePresentation();
  const formationPresentation = formationTheme.presentation;

  // ⚠️ **封面帧**（§11.4）：point part 区间里挑一帧；**没有** point part → 全曲挑。
  const pointPart = readPointPart(material);
  const coverFrame = pickCoverFrame(buildCoverCandidates(material), pointPart, fps);

  const bridge: ExportBridge = {
    ready: false,
    frameCount,
    fps,
    renderFrame(t: number): Promise<string> {
      // ⚠️⚠️ **「画」与「读」在同一个 rAF 回调里**（§11.2 · 黑屏视频的头号成因）。
      return new Promise<string>((resolve, reject) => {
        requestAnimationFrame(() => {
          try {
            player.renderAt(t);
            const pixels = readPixels(canvas);
            // ⚠️ **WebGL 的行是自下而上**的 → 视频要自上而下 → **翻行**。
            resolve(toBase64(flipRowsVertically(pixels, canvas.width, canvas.height)));
          } catch (error: unknown) {
            reject(error instanceof Error ? error : new Error(String(error)));
          }
        });
      });
    },
    formationDataUrl(time: number): string {
      const target = document.createElement('canvas');
      target.width = FORMATION_SIZE;
      target.height = FORMATION_SIZE;
      const ctx = target.getContext('2d');
      if (ctx === null) throw new Error('拿不到 2D 上下文（队形图画不出来）');
      // ⚠️ **共享层的 `drawFormation`**（**唯一的绘制实现** · R10）
      // → 工具台 / 导出 / 产品端**同一函数**。
      drawFormation(ctx, {
        members: formation.members,
        rootTracks: formation.rootTracks,
        formationEvents: formation.formationEvents,
        time,
        presentation: formationPresentation,
        background: formationTheme.background,
        viewport: { width: FORMATION_SIZE, height: FORMATION_SIZE },
      });
      return target.toDataURL('image/png');
    },
    coverDataUrl(frame: number): string {
      player.renderAt(frame / fps);
      return canvas.toDataURL('image/jpeg', 0.92);
    },
    coverFrame: (): number | null => coverFrame,
  };
  window.__export = bridge;
  bridge.ready = true;
  document.body.dataset.exportReady = '1';
}

/**
 * **读包里的 point part**（**没有就 `null`** · §11.4）。
 *
 * ⚠️ 读包路径**不校验** `annotations.point_part`（类型上是 `unknown`）
 * → 这里**自己收窄**（形状不对 → 当成没有）。
 *
 * @param material 运行时素材包
 * @returns 区间（秒）或 `null`
 */
function readPointPart(material: Material): { readonly start: number; readonly end: number } | null {
  const raw = material.annotations?.point_part;
  if (typeof raw !== 'object' || raw === null) return null;
  const start = (raw as { start?: unknown }).start;
  const end = (raw as { end?: unknown }).end;
  if (typeof start !== 'number' || typeof end !== 'number') return null;
  if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) return null;
  return { start, end };
}

/**
 * **从 WebGL 画布读回 RGBA 像素**。
 *
 * ⚠️ **必须在画完的**同一个任务里**调用**（`preserveDrawingBuffer: false`）。
 *
 * @param canvas 画布
 * @returns RGBA 字节（**自下而上**的行序）
 */
function readPixels(canvas: HTMLCanvasElement): Uint8Array {
  // ⚠️ **只要 WebGL2**（three.js 的运行期上下文就是它 · 读回的是同一个上下文）。
  const gl = canvas.getContext('webgl2');
  if (gl === null) throw new Error('拿不到 WebGL 上下文（读不回像素）');
  const width = canvas.width;
  const height = canvas.height;
  const buffer = new Uint8Array(width * height * 4);
  gl.readPixels(0, 0, width, height, gl.RGBA, gl.UNSIGNED_BYTE, buffer);
  return buffer;
}

void main().catch((error: unknown) => {
  delete window.__export;
  document.body.dataset.exportError = '1';
  console.error('[export] 导出页失败', error);
});