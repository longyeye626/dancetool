/**
 * **T09 单测** —— `renderAt` 的**出画侧** / **相机 6 模式** / **深度线索四层** /
 * **镜像语义** / **无 WebGL 的投影路径**（审计 AF9 的人工左右核对的依据）。
 *
 * ⚠️ **判据分型**（审计 S2）：这里的每条断言都写成**能被证伪**的形式 ——
 *   「两两不同」用 `Set` 的**基数**判；「逐层开关」用**逐项数值比对**判；
 *   「纯函数」用**两次结果的完整序列化**比对（不是「没抛错」）。
 *
 * ⚠️ **本文件不需要 WebGL、不需要浏览器** —— 走的是**渲染计划**这条**纯计算**的路
 *   （`Player.getRenderPlan()` / `Player.projectJoint()`）。
 */
import { describe, expect, it } from 'vitest';

import { readMaterial, type Material as MaterialPackage } from '../src/core/model';
import { CONF_OFFSET, FACING_OFFSET, FULL_STRIDE, XYZ_STRIDE } from '../src/core/stride';
import type { CameraMode } from '../src/player/camera';
import type { DepthCue } from '../src/player/presentation';
import { createPlayer } from '../src/player/player';
import type { PlannedItem, PlannedJoint, RenderPlan } from '../src/player/render-plan';
import { createViewState } from '../src/player/view-state';
import { BASE_FRAME_COUNT, makeBasePackage, makeRootTrackBuffer } from './helpers/base-package';
import {
  FRAMES,
  JOINTS,
  POSE,
  makeOffsetPlayerMaterial,
  makePlayerMaterial,
  makePlayerMotion,
} from './helpers/player-package';

/** 相机六档位（**逐个都要有断言**）。 */
const MODES: readonly CameraMode[] = ['front', 'back', 'side', 'top', 'free', 'follow'];

/** 深度线索四层（**逐层都要能单独关掉**）。 */
const ALL_CUES: readonly DepthCue[] = ['painter', 'stroke_width', 'brightness', 'back_dim'];

/**
 * 造一份渲染计划（**走 Player 的完整管线** → 与真实出画**同一份**代码）。
 *
 * @param opts 选项
 * @returns 渲染计划
 */
function makePlan(opts: {
  material?: MaterialPackage;
  camera?: CameraMode;
  cues?: readonly DepthCue[];
  mirror?: boolean;
  width?: number;
  height?: number;
  time?: number;
  interpolation?: 'none' | 'linear';
  /** 画面比例（**决定 `figureHeightRatio`** —— 构图参数）。 */
  aspect?: '16:9' | '9:16' | '1:1';
}): RenderPlan {
  const material = opts.material ?? makePlayerMaterial();
  const viewState = createViewState({
    mirror: opts.mirror ?? false,
    // ⚠️ 用 `'both'`：**线段骨架**（绝对 px 线宽的那一层）只有这个形态下才存在。
    figure: 'both',
    depthCues: opts.cues,
  });
  const player = createPlayer({
    material,
    viewState,
    view: { camera: opts.camera ?? 'front', aspect: opts.aspect ?? '16:9' },
  });
  if (opts.interpolation !== undefined) player.transport.setInterpolation(opts.interpolation);
  player.setRenderSize(opts.width ?? 1280, opts.height ?? 720);
  player.renderAt(opts.time ?? 0.4);
  const plan = player.getRenderPlan();
  player.dispose();
  return plan;
}

/**
 * 取一个关节的屏幕坐标（**找不到就抛** —— 不许静默返回 `undefined`）。
 *
 * @param plan 渲染计划
 * @param jointName 关节名
 * @returns 关节的屏幕坐标
 */
function jointOf(plan: RenderPlan, jointName: string): PlannedJoint {
  const found = plan.joints.find((joint) => joint.jointName === jointName);
  if (found === undefined) throw new Error(`渲染计划里找不到关节 ${jointName}`);
  return found;
}

/**
 * 取一个绘制项（**找不到就抛**）。
 *
 * @param plan 渲染计划
 * @param id 绘制项 id
 * @returns 绘制项
 */
function itemOf(plan: RenderPlan, id: string): PlannedItem {
  const found = plan.items.find((item) => item.id === id);
  if (found === undefined) throw new Error(`渲染计划里找不到绘制项 ${id}`);
  return found;
}


/**
 * 造一份「**facing 固定**」的运行时素材包（成员级压暗的**唯一变量** = 朝向）。
 *
 * ⚠️ **为什么要它**（审计 **AJ4 · P3**）：`back_dim` 的口径是**两级**（成员级 × 逐件级），
 *   而既有 6 例断言**都不锁定两级结构** → 把成员级改成恒 1，测试**照样绿**。
 *   → 这里造两份**只有 facing 不同**的包：facing = 0（**面向**相机 → 成员级 = 1）
 *   与 facing = π（**背对**相机 → 成员级 = 0.6）。
 *
 * @param facing 朝向角（弧度）
 * @returns 运行时素材包
 */
function makeFixedFacingMaterial(facing: number): MaterialPackage {
  const pkg = makeBasePackage() as unknown as Record<string, unknown>;
  const motion = makePlayerMotion();
  const buffer = new ArrayBuffer(FRAMES * FULL_STRIDE * 4);
  const values = new Float32Array(buffer);
  const cos = Math.cos(facing);
  const sin = Math.sin(facing);
  for (let frame = 0; frame < FRAMES; frame += 1) {
    for (let joint = 0; joint < JOINTS.length; joint += 1) {
      const name = JOINTS[joint];
      const local = name === undefined ? undefined : POSE[name];
      if (local === undefined) continue;
      const [x, y, z] = local;
      const base = frame * FULL_STRIDE + joint * XYZ_STRIDE;
      values[base] = x * cos + z * sin;
      values[base + 1] = y;
      values[base + 2] = -x * sin + z * cos;
      values[frame * FULL_STRIDE + CONF_OFFSET + joint] = 1;
    }
    values[frame * FULL_STRIDE + FACING_OFFSET] = facing;
  }
  motion['motion/center.bin'] = buffer;
  return readMaterial(pkg, motion);
}

/** 面向相机的成员（facing = 0 → 成员级压暗系数 = 1）。 */
function makeFrontFacingMaterial(): MaterialPackage {
  return makeFixedFacingMaterial(0);
}

/** 背对相机的成员（facing = π → 成员级压暗系数 = 0.6）。 */
function makeBackFacingMaterial(): MaterialPackage {
  return makeFixedFacingMaterial(Math.PI);
}

describe('T09 · renderAt(t) 的出画侧与纯函数', () => {
  it('同一个 (t, material, viewState, view) 连续两次 → 渲染计划**逐位相同**', () => {
    const material = makePlayerMaterial();
    const viewState = createViewState({ figure: 'both' });
    const player = createPlayer({ material, viewState, view: { camera: 'front', aspect: '16:9' } });
    player.setRenderSize(1280, 720);
    player.renderAt(0.4);
    const first = JSON.stringify(player.getRenderPlan());
    // 故意**插一段别的时刻** → 再回到同一个 t（累加型实现的经典破绽就在这里）。
    player.renderAt(0.9);
    player.renderAt(0.13);
    player.renderAt(0.4);
    const second = JSON.stringify(player.getRenderPlan());
    expect(second).toBe(first);
    player.dispose();
  });

  it('两个**独立**的 Player 渲染同一帧 → 渲染计划**逐位相同**', () => {
    const material = makePlayerMaterial();
    const a = createPlayer({ material, view: { camera: 'back', aspect: '16:9' } });
    const b = createPlayer({ material, view: { camera: 'back', aspect: '16:9' } });
    a.setRenderSize(1280, 720);
    b.setRenderSize(1280, 720);
    a.renderAt(0.4);
    b.renderAt(0.4);
    expect(JSON.stringify(b.getRenderPlan())).toBe(JSON.stringify(a.getRenderPlan()));
    a.dispose();
    b.dispose();
  });

  it('渲染计划里的关节坐标 **===** `projectJoint()`（无 WebGL 路径是**唯一**的那一份）', () => {
    const player = createPlayer({ material: makePlayerMaterial(), view: { camera: 'front' } });
    player.setRenderSize(1280, 720);
    player.renderAt(0.4);
    const plan = player.getRenderPlan();
    const fromPlan = jointOf(plan, 'l_wrist');
    const fromApi = player.projectJoint('center', 'l_wrist');
    expect(fromApi.x).toBe(fromPlan.x);
    expect(fromApi.y).toBe(fromPlan.y);
    expect(fromApi.visible).toBe(fromPlan.visible);
    player.dispose();
  });

  it('`projectJoint()` 问一个不在帧里的关节 → 抛 PlayerError（不静默）', () => {
    const player = createPlayer({ material: makePlayerMaterial() });
    player.renderAt(0.1);
    expect(() => player.projectJoint('center', 'not_a_joint')).toThrow(/不在当前帧里/);
    player.dispose();
  });
});

describe('T09 · 相机 6 模式', () => {
  it('六种机位 → **投影结果两两不同**（逐个有断言）', () => {
    // ⚠️ 主体成员**不在舞台中心** → `follow` 档的机位与 `front` **确实不同**。
    const material = makeOffsetPlayerMaterial(-0.8, 0.5);
    const signatures = MODES.map((mode) => {
      const plan = makePlan({ material, camera: mode });
      return JSON.stringify(
        plan.joints.map((joint) => [joint.jointName, joint.x, joint.y, joint.visible]),
      );
    });
    expect(new Set(signatures).size).toBe(MODES.length);
  });

  it('`front` 档：解剖学左手在画面**右侧**；`back` 档：**关系相反**', () => {
    const front = makePlan({ camera: 'front', time: 0 });
    const back = makePlan({ camera: 'back', time: 0 });
    const lf = jointOf(front, 'l_wrist');
    const rf = jointOf(front, 'r_wrist');
    const lb = jointOf(back, 'l_wrist');
    const rb = jointOf(back, 'r_wrist');
    expect(lf.x).toBeGreaterThan(rf.x);
    expect(lb.x).toBeLessThan(rb.x);
  });

  it('`top` 档：**+X 在右、+Z 在下**（正上方俯视、非镜像 —— `AGENTS.md` §9）', () => {
    const top = makePlan({ camera: 'top', time: 0 });
    const l = jointOf(top, 'l_wrist');
    const r = jointOf(top, 'r_wrist');
    // 右手系：+X = 角色左手方向 → 俯视图上**左手在右**。
    expect(l.x).toBeGreaterThan(r.x);
  });

  it('`follow` 档跟随**主体成员**（主体平移 → 机位跟着平移）', () => {
    const material = makeOffsetPlayerMaterial(-0.8, 0.5);
    const followed = makePlan({ material, camera: 'follow', time: 0.4 });
    const fixed = makePlan({ material, camera: 'front', time: 0.4 });
    expect(followed.camera.position.x).not.toBe(fixed.camera.position.x);
    // 跟随档下，主体**仍然在画面中央附近**（注视点 = 主体的走位）。
    expect(followed.camera.target.x).toBeCloseTo(-0.8, 6);
  });
});

describe('T09 · 深度线索四层（逐层可独立开关）', () => {
  it('**画家算法**：关掉这一层 → **画家序改变**（否则那一层是假的）', () => {
    const on = makePlan({ cues: ALL_CUES });
    const off = makePlan({ cues: ['stroke_width', 'brightness', 'back_dim'] });
    expect(on.items.map((item) => item.id)).not.toEqual(off.items.map((item) => item.id));
    // ⚠️ **按 id 比**（数组顺序变了 → 同一个 id 的 order 必然变了）。
    const offOrderById = new Map(off.items.map((item) => [item.id, item.order]));
    const orderChanged = on.items.some((item) => offOrderById.get(item.id) !== item.order);
    expect(orderChanged).toBe(true);
  });

  it('**线宽**：关掉这一层 → 线宽（px）改变', () => {
    const on = makePlan({ cues: ALL_CUES });
    const off = makePlan({ cues: ['painter', 'brightness', 'back_dim'] });
    // ⚠️ **线宽层作用在「线段骨架」上**（剪影粗骨是「身体」，半径是米制的）。
    const skeletonWidths = (plan: RenderPlan): number[] =>
      plan.items.filter((item) => item.kind === 'skeleton_bone').map((item) => item.strokeWidthPx);
    expect(skeletonWidths(on)).not.toEqual(skeletonWidths(off));
    // 关掉之后**每条**线段骨架的线宽都等于呈现参数里的那一个绝对值。
    for (const width of skeletonWidths(off)) expect(width).toBe(4);
  });

  it('**明度**：关掉这一层 → 明度系数改变', () => {
    const on = makePlan({ cues: ALL_CUES });
    const off = makePlan({ cues: ['painter', 'stroke_width', 'back_dim'] });
    expect(on.items.map((item) => item.brightness)).not.toEqual(
      off.items.map((item) => item.brightness),
    );
    for (const item of off.items) expect(item.brightness).toBe(1);
  });

  it('**背向压暗**：关掉这一层 → 压暗系数改变（`back` 档看的是背面）', () => {
    const on = makePlan({ camera: 'back', cues: ALL_CUES });
    const off = makePlan({ camera: 'back', cues: ['painter', 'stroke_width', 'brightness'] });
    expect(on.items.map((item) => item.dim)).not.toEqual(off.items.map((item) => item.dim));
    for (const item of off.items) expect(item.dim).toBe(1);
    // `back` 档 + 舞者面向 1 点 → 相机看到的是**背面** → **真的压暗了**。
    expect(on.items.every((item) => item.dim < 1)).toBe(true);
  });

  it('四层**同时**关掉 → 绘制参数回到「无深度线索」的恒等状态', () => {
    const off = makePlan({ cues: [] });
    for (const item of off.items) {
      expect(item.brightness).toBe(1);
      expect(item.dim).toBe(1);
    }
    // 线宽层关掉 → **每条**线段骨架都回到呈现参数里的那一个绝对值。
    for (const item of off.items.filter((entry) => entry.kind === 'skeleton_bone')) {
      expect(item.strokeWidthPx).toBe(4);
    }
  });
});

describe('T09 · 镜像语义', () => {
  it('镜像：**8 点方位文案不变**、**颜色不换边**、**几何翻转**', () => {
    const normal = makePlan({ mirror: false });
    const mirrored = makePlan({ mirror: true });

    // ① **8 点方位文案不变**（它描述的是**舞台方位**，不是画面方位）。
    expect(mirrored.members[0]?.facingLabel).toBe(normal.members[0]?.facingLabel);
    expect(mirrored.members[0]?.facing).toBe(normal.members[0]?.facing);

    // ② **颜色不换边**：左手那一条**始终**是同一个颜色（红系），只是跑到了画面另一侧。
    const normalLeft = itemOf(normal, 'silhouette-bone:l_wrist');
    const mirroredLeft = itemOf(mirrored, 'silhouette-bone:l_wrist');
    expect(mirroredLeft.color).toBe(normalLeft.color);
    expect(mirroredLeft.side).toBe('left');

    // ③ **几何翻转**：画面左右对调（关于画面中线对称）。
    const ln = jointOf(normal, 'l_wrist');
    const rn = jointOf(normal, 'r_wrist');
    const lm = jointOf(mirrored, 'l_wrist');
    const rm = jointOf(mirrored, 'r_wrist');
    expect(ln.x).toBeGreaterThan(rn.x);
    expect(lm.x).toBeLessThan(rm.x);
    expect(lm.x + ln.x).toBeCloseTo(1280, 6);
    expect(rm.x + rn.x).toBeCloseTo(1280, 6);
  });

  it('镜像：**不碰数据**（朝向角、走位、8 点文案全部不变）', () => {
    const normal = makePlan({ mirror: false });
    const mirrored = makePlan({ mirror: true });
    expect(mirrored.members[0]?.root).toEqual(normal.members[0]?.root);
    expect(mirrored.items.map((item) => item.from)).toEqual(normal.items.map((item) => item.from));
  });
});

describe('T09 · 线宽是绝对 px', () => {
  it('视口放大 2 倍 → 线宽的**像素值不变**（世界半径按视口高度反比缩放）', () => {
    const small = makePlan({ width: 1280, height: 720 });
    const large = makePlan({ width: 2560, height: 1440 });
    const s = itemOf(small, 'skeleton-bone:l_wrist');
    const l = itemOf(large, 'skeleton-bone:l_wrist');
    expect(l.strokeWidthPx).toBe(s.strokeWidthPx);
    // 世界半径 × 视口高度 = 常数 → 画出来的像素宽度**一样**。
    expect(l.radiusM * 1440).toBeCloseTo(s.radiusM * 720, 9);
  });

  it('线宽**不是**视口比例（视口变大时世界半径变小）', () => {
    const small = makePlan({ width: 1280, height: 720 });
    const large = makePlan({ width: 2560, height: 1440 });
    const s = itemOf(small, 'skeleton-bone:l_wrist');
    const l = itemOf(large, 'skeleton-bone:l_wrist');
    expect(l.radiusM).toBeLessThan(s.radiusM);
  });
});

describe('T09 · 插值只读 transport.interpolation', () => {
  it('`none`（默认）→ **定格到帧**（半帧位置与整帧位置完全一样）', () => {
    const atFrame = makePlan({ time: 0.5 });
    const halfFrame = makePlan({ time: 0.5 + 1 / 60 });
    expect(jointOf(halfFrame, 'l_wrist').x).toBe(jointOf(atFrame, 'l_wrist').x);
    expect(jointOf(halfFrame, 'l_wrist').y).toBe(jointOf(atFrame, 'l_wrist').y);
  });

  it('`linear` → 在帧间**真的插值**（与定格结果不同）', () => {
    const atFrame = makePlan({ time: 0.5 });
    const linear = makePlan({ time: 0.5 + 1 / 60, interpolation: 'linear' });
    expect(jointOf(linear, 'l_wrist').x).not.toBe(jointOf(atFrame, 'l_wrist').x);
  });
});

describe('T09 · 【人工左右核对】的证据（AF9 的前置）', () => {
  it('`front` 档：`l_wrist` 的屏幕 x **>** `r_wrist` 的屏幕 x（左手在画面右侧）', () => {
    const player = createPlayer({
      material: makePlayerMaterial(),
      view: { camera: 'front', aspect: '16:9' },
    });
    player.setRenderSize(1280, 720);
    player.renderAt(0);
    const left = player.projectJoint('center', 'l_wrist');
    const right = player.projectJoint('center', 'r_wrist');
    expect(left.visible).toBe(true);
    expect(right.visible).toBe(true);
    expect(left.x).toBeGreaterThan(right.x);
    player.dispose();
  });

  it('镜像 → 两者**互换**；`back` 档 → **再次互换**', () => {
    const player = createPlayer({
      material: makePlayerMaterial(),
      view: { camera: 'front', aspect: '16:9' },
    });
    player.setRenderSize(1280, 720);
    player.renderAt(0);
    const normalLeft = player.projectJoint('center', 'l_wrist');
    const normalRight = player.projectJoint('center', 'r_wrist');
    expect(normalLeft.x).toBeGreaterThan(normalRight.x);

    player.viewState.set({ mirror: true });
    player.renderAt(0);
    const mirroredLeft = player.projectJoint('center', 'l_wrist');
    const mirroredRight = player.projectJoint('center', 'r_wrist');
    expect(mirroredLeft.x).toBeLessThan(mirroredRight.x);

    player.viewState.set({ mirror: false });
    player.setCamera('back');
    player.renderAt(0);
    const backLeft = player.projectJoint('center', 'l_wrist');
    const backRight = player.projectJoint('center', 'r_wrist');
    expect(backLeft.x).toBeLessThan(backRight.x);
    player.dispose();
  });

  it('渲染计划带**绘制指令**（像素坐标）→ 预览图可以**不靠浏览器**产出', () => {
    const plan = makePlan({ time: 0 });
    expect(plan.draws.length).toBeGreaterThan(0);
    for (const draw of plan.draws) {
      if (draw.kind === 'line') {
        expect(Number.isFinite(draw.x1)).toBe(true);
        expect(Number.isFinite(draw.x2)).toBe(true);
      } else {
        expect(Number.isFinite(draw.x)).toBe(true);
      }
    }
    // 线段有**绝对 px** 的线宽。
    const line = plan.draws.find((draw) => draw.kind === 'line');
    expect(line).toBeDefined();
    if (line !== undefined && line.kind === 'line') expect(line.strokeWidthPx).toBeGreaterThan(0);
  });
});

/**
 * 造一份**只有 root 轨**（**没有 full 轨**）的运行时素材包。
 *
 * ⚠️ **为什么需要它**（第三十六轮 · 审计 **AH8**）：`follow` 的「主体」= **第一条 full 轨**的成员；
 *   **没有 full 轨**时 → 跟随**舞台中心**、**画面为空**（没有 3D 人偶可画）—— 但**不崩、不报错**。
 *
 * @returns 运行时素材包
 */
function makeRootOnlyMaterial(): MaterialPackage {
  const pkg = makeBasePackage() as unknown as Record<string, unknown>;
  const choreo = pkg['choreo'] as {
    tracks: Record<string, unknown>[];
    members: Record<string, unknown>[];
  };
  choreo.tracks = choreo.tracks.filter((track) => track['kind'] === 'root');
  choreo.members = choreo.members.filter((member) => member['member_id'] === 'left');
  // 覆盖记录指向已不存在的成员 'center' → 一并去掉（否则读包路径会报错）。
  pkg['annotations'] = {};
  return readMaterial(pkg, { 'motion/left.root.bin': makeRootTrackBuffer(BASE_FRAME_COUNT) });
}

describe('第三十六轮 · 三条口径定稿（AH2 / AH7 / AH9）+ AH5 / AH6 / AH8', () => {
  it('`top` 档：注视点 = **舞台中心的地面点**，相机高度**固定 6 m**（审计 AH7 定稿）', () => {
    const top = makePlan({ camera: 'top', time: 0 });
    expect(top.camera.target.x).toBe(0);
    expect(top.camera.target.y).toBe(0);
    expect(top.camera.target.z).toBe(0);
    expect(top.camera.position.x).toBe(0);
    expect(top.camera.position.y).toBe(6);
    expect(top.camera.position.z).toBe(0);
  });

  it('`top` 档：**不吃 `figureHeightRatio`**（构图比例变了 → 机位逐位不变；`front` 档则**必变**）', () => {
    const wide = makePlan({ camera: 'top', aspect: '16:9', time: 0 });
    const tall = makePlan({ camera: 'top', aspect: '9:16', time: 0 });
    expect(JSON.stringify(tall.camera)).toBe(JSON.stringify(wide.camera));
    // ⚠️ **反证**：同样的比例变化在 `front` 档**确实**改变了机位
    //   （否则上一条可能是「比例压根没变」的恒真断言）。
    const wideFront = makePlan({ camera: 'front', aspect: '16:9', time: 0 });
    const tallFront = makePlan({ camera: 'front', aspect: '9:16', time: 0 });
    expect(JSON.stringify(tallFront.camera)).not.toBe(JSON.stringify(wideFront.camera));
  });

  it('`free` 档：**固定的前右上 3/4 默认机位**（确定性；审计 AH9 定稿）', () => {
    const free = makePlan({ camera: 'free', time: 0 });
    const dx = free.camera.position.x - free.camera.target.x;
    const dy = free.camera.position.y - free.camera.target.y;
    const dz = free.camera.position.z - free.camera.target.z;
    // 相机在 **+X / +Z / 上方**（前右上 3/4）—— 横向与纵深分量相等。
    expect(dx).toBeGreaterThan(0);
    expect(dy).toBeGreaterThan(0);
    expect(dz).toBeGreaterThan(0);
    expect(dx).toBeCloseTo(dz, 6);
    // 确定性：两个**独立**的 Player → 机位逐位相同（纯函数）。
    const again = makePlan({ camera: 'free', time: 0 });
    expect(JSON.stringify(again.camera)).toBe(JSON.stringify(free.camera));
  });

  it('`follow` 档：**没有 full 轨** → 跟随舞台中心、**画面为空**、**不崩**（审计 AH8）', () => {
    const material = makeRootOnlyMaterial();
    const plan = makePlan({ material, camera: 'follow', time: 0 });
    expect(plan.camera.target.x).toBe(0);
    expect(plan.camera.target.z).toBe(0);
    // 没有 3D 人偶 → **画不出任何东西**（但**不抛错**）。
    expect(plan.members.length).toBe(0);
    expect(plan.items.length).toBe(0);
  });

  it('画家序层：**只影响 `order`**（颜色 / 线宽 / 明度 / 压暗**逐位不变**）→ 像素层面无独立贡献（审计 AH2）', () => {
    const on = makePlan({ cues: ALL_CUES });
    const off = makePlan({ cues: ['stroke_width', 'brightness', 'back_dim'] });
    const pixels = (plan: RenderPlan): [string, string, number, number, number, number][] =>
      plan.items
        .map(
          (item) =>
            [
              item.id,
              item.color,
              item.strokeWidthPx,
              item.radiusM,
              item.brightness,
              item.dim,
            ] as [string, string, number, number, number, number],
        )
        .sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0));
    expect(pixels(off)).toEqual(pixels(on));
    // 但 `order` **必变** → 这一层**仍然可证伪**（可证伪点在**渲染计划层**）。
    const offOrder = new Map(off.items.map((item) => [item.id, item.order]));
    expect(on.items.some((item) => offOrder.get(item.id) !== item.order)).toBe(true);
  });

  it('线宽层**只作用在「线段骨架」**：剪影粗骨的像素宽度**不随这一层变**（审计 AH5）', () => {
    const on = makePlan({ cues: ALL_CUES });
    const off = makePlan({ cues: ['painter', 'brightness', 'back_dim'] });
    const silhouette = (plan: RenderPlan): number[] =>
      plan.items.filter((item) => item.kind === 'silhouette_bone').map((item) => item.strokeWidthPx);
    expect(silhouette(off)).toEqual(silhouette(on));
    // 线段骨架则**必变**（这一层确实作用在它身上）。
    const skeleton = (plan: RenderPlan): number[] =>
      plan.items.filter((item) => item.kind === 'skeleton_bone').map((item) => item.strokeWidthPx);
    expect(skeleton(off)).not.toEqual(skeleton(on));
  });
});

describe('T10 · AH6：背向压暗的**两级**语义（成员级 × 逐件级）', () => {
  it('**成员级**：背对相机的成员 → 成员级系数 ≈ 0.6（面向相机时 = 1）', () => {
    // ⚠️ 成员**背对**相机（facing = π）→ 视线与身体前方同向 → **成员级**压暗到 `BACK_DIM_SCALE`。
    const back = makePlan({ material: makeBackFacingMaterial(), camera: 'front', cues: ALL_CUES });
    const front = makePlan({ material: makeFrontFacingMaterial(), camera: 'front', cues: ALL_CUES });
    expect(back.items.length).toBeGreaterThan(0);
    // ⚠️ **成员级 = max(dim)**（逐件级 ≤ 1）→ 面向相机时 = 1、背对相机时 ≈ 0.6。
    //   （相机**略微俯视** → 视线与水平的「身体前方」夹角很小 → 背对时实测 0.6005 而非恰好 0.6）。
    const memberLevel = (plan: RenderPlan): number =>
      plan.items.reduce((max, item) => Math.max(max, item.dim), 0);
    expect(memberLevel(front)).toBeCloseTo(1, 6);
    expect(memberLevel(back)).toBeGreaterThanOrEqual(0.59);
    expect(memberLevel(back)).toBeLessThanOrEqual(0.61);
    // ⚠️ **反证**：把成员级改成恒 1 → 背对时 max(dim) = 1 → 这条断言**变红**。
    expect(memberLevel(back)).toBeLessThan(memberLevel(front));
  });

  it('**逐件级**：成员级 = 1 时仍有项的 `dim` < 1；同成员内的 `dim` **不全相等**（两级结构）', () => {
    // ⚠️ 成员**面向**相机（facing = 0）→ 成员级 = 1（相机看到的是正面，不压暗）。
    const plan = makePlan({ material: makeFrontFacingMaterial(), camera: 'front', cues: ALL_CUES });
    expect(plan.items.length).toBeGreaterThan(0);
    // 逐件级**确实在压暗某些件**（否则这一层只有一个成员级 → 两级语义塌成一级）。
    expect(plan.items.some((item) => item.dim < 1)).toBe(true);
    // 逐件级的下界 = `BACK_DIM_SCALE`（0.6）→ 成员级 = 1 时 `dim` 落在 [0.6, 1]。
    for (const item of plan.items) {
      expect(item.dim).toBeGreaterThanOrEqual(0.6 - 1e-9);
      expect(item.dim).toBeLessThanOrEqual(1 + 1e-9);
    }
    // ⚠️ **两级结构的直接证据**：同一成员内 `dim` **不全相等**（只有一级 → 全部相等）。
    const distinct = new Set(plan.items.map((item) => item.dim));
    expect(distinct.size).toBeGreaterThan(1);
    // ⚠️ **反证**：把逐件级改成恒 1 → 没有 `dim < 1` 的项 → 这条断言**变红**。
  });
});
