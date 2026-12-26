/**
 * **渲染计划** —— 一帧的**全部绘制参数**（纯计算，无 WebGL 也能得到）。
 *
 * ⚠️ **为什么要有这一层**（T09 · 审计 §7I.3 的判据 ③ / ④）：
 *   深度线索四层（画家算法 / 线宽 / 明度 / 背向压暗）必须**逐层可独立开关**，
 *   且「关掉任何一层 → **绘制参数必须变**」**必须可证伪**。
 *   → 把「这一帧要画什么、按什么顺序画、每件多粗、多亮、多暗」**算成一份数据**，
 *     再由场景层**照着它执行** → 无浏览器也能逐层断言。
 *
 * ⚠️ **「绘制参数」≠「像素画面」**（第三十六轮 · 审计 **AH2** 定稿）：
 *   本模块是**可证伪的那一层** —— 四层里关掉任何一层，**绘制参数**
 *   （`order` / `strokeWidthPx` / `brightness` / `dim`）都必变。
 *   但**像素画面必变只对第 2 ~ 4 层成立**：**第 1 层（画家序）在 WebGL 路径由深度缓冲接管**
 *   （不透明物体由 z-buffer 决定遮挡 → `renderOrder` 的先后**不改变最终像素**）
 *   → **像素基线证伪不了第 1 层**（⚠️ T10 的基线说明必须写明这一条）。
 *
 * ⚠️ **纯函数**：同一个 (素材, 帧, 相机, 视口, 呈现参数, 镜像) → **逐位相同**的计划
 *   （R9 / §3.4 规则 4：渲染结果必须是 schema_version 的纯函数）。
 *
 * ⚠️ **颜色不写死**：基色来自 resolvePresentation() 的调色板；本模块只**做系数缩放**。
 * ⚠️ **线宽是绝对 px**：strokeWidthPx 来自呈现参数（3 / 4 / 5），
 *   **不随视口比例缩放** → 视口放大 2 倍，画出来的线宽**像素值不变**。
 */
import * as THREE from 'three';

import { facingToPoints } from '@material/material/core/model';
import type { Material as MaterialPackage, Vec3 } from '@material/material/core/model';

import type { CameraPose } from './camera.js';
import type { FigureAssembly, FigureDrawItem, FigureItemKind } from './figure.js';
import type { DepthCue, ResolvedPresentation } from './presentation.js';

/** 视口尺寸（像素）。 */
export interface PlanViewport {
  /** 宽（像素）。 */
  readonly width: number;
  /** 高（像素）。 */
  readonly height: number;
}

/** **一个绘制项的种类**（与 figure.ts 的 FigureItemKind 一一对应）。 */
export type PlannedItemKind = FigureItemKind;

/** **一个绘制项**（渲染计划里的一条记录）。 */
export interface PlannedItem {
  /** 稳定 id（= 几何体的 name）。 */
  readonly id: string;
  /** 所属成员 id。 */
  readonly memberId: string;
  /** 种类。 */
  readonly kind: PlannedItemKind;
  /** 所属关节名。 */
  readonly jointName: string;
  /** 父关节名（没有则是 null）。 */
  readonly parentJointName: string | null;
  /** 左右侧（**颜色始终标记解剖学左右**；镜像**不换边**）。 */
  readonly side: 'left' | 'right' | 'center';
  /** **画家序**（**小的先画** = 远的先画）。 */
  readonly order: number;
  /** 相机空间深度（米；越大越远）。 */
  readonly depth: number;
  /** 线宽（**绝对 px**；与视口比例无关）。 */
  readonly strokeWidthPx: number;
  /** 世界半径（米）；骨段 = 由 strokeWidthPx 与深度**反算**出来的半径。 */
  readonly radiusM: number;
  /** 明度系数（0 ~ 1；1 = 不压暗）。 */
  readonly brightness: number;
  /** 背向压暗系数（0 ~ 1；1 = 不压暗）。 */
  readonly dim: number;
  /** 最终颜色（hex；= 基色 × 明度 × 压暗）。 */
  readonly color: string;
  /** 起点的世界坐标（米）。 */
  readonly from: Vec3;
  /** 终点的世界坐标（米）。 */
  readonly to: Vec3;
}

/**
 * **一个关节的屏幕坐标**（**无 WebGL 路径的产物** —— 审计 AF9 的人工左右核对的依据）。
 */
export interface PlannedJoint {
  /** 所属成员 id。 */
  readonly memberId: string;
  /** 关节名。 */
  readonly jointName: string;
  /** 左右侧。 */
  readonly side: 'left' | 'right' | 'center';
  /** 屏幕横坐标（像素；左上原点）。 */
  readonly x: number;
  /** 屏幕纵坐标（像素；左上原点）。 */
  readonly y: number;
  /** 是否在相机前方（可见）。 */
  readonly visible: boolean;
  /** 相机空间深度（米）。 */
  readonly depth: number;
}

/**
 * **一个成员**（含 8 点方位文案 —— **不随镜像改变**）。
 */
export interface PlannedMember {
  /** 成员 id。 */
  readonly memberId: string;
  /** 朝向角（**弧度**）。 */
  readonly facing: number;
  /** 8 点方位文案（舞者口径；**描述舞台方位，不随镜像改变**）。 */
  readonly facingLabel: string;
  /** 走位（地面投影，米）。 */
  readonly root: Vec3;
}

/**
 * **一个绘制指令**（**像素坐标**；预览与「无 WebGL 出画」都用它）。
 */
export type PlannedDraw =
  | {
      readonly kind: 'line';
      readonly id: string;
      readonly order: number;
      readonly color: string;
      readonly strokeWidthPx: number;
      readonly x1: number;
      readonly y1: number;
      readonly x2: number;
      readonly y2: number;
    }
  | {
      readonly kind: 'disc';
      readonly id: string;
      readonly order: number;
      readonly color: string;
      readonly radiusPx: number;
      readonly x: number;
      readonly y: number;
    }
  | {
      readonly kind: 'ellipse';
      readonly id: string;
      readonly order: number;
      readonly color: string;
      readonly rxPx: number;
      readonly ryPx: number;
      readonly x: number;
      readonly y: number;
    };

/**
 * **一帧的渲染计划**（**纯计算**的产物）。
 */
export interface RenderPlan {
  /** 帧号（全局）。 */
  readonly frame: number;
  /** 机位。 */
  readonly camera: CameraPose;
  /** 视口（像素）。 */
  readonly viewport: PlanViewport;
  /** 是否镜像（**只翻转画面**：颜色不换边、8 点文案不变）。 */
  readonly mirror: boolean;
  /** **实际生效**的深度线索层。 */
  readonly depthCues: readonly DepthCue[];
  /** 成员（含 8 点方位文案）。 */
  readonly members: readonly PlannedMember[];
  /** 绘制项（**按画家序排好**；order 小的先画）。 */
  readonly items: readonly PlannedItem[];
  /** 关节的屏幕坐标（**无 WebGL 路径**）。 */
  readonly joints: readonly PlannedJoint[];
  /** 绘制指令（**像素坐标**；预览用）。 */
  readonly draws: readonly PlannedDraw[];
}

/** 深度线索的系数（**逐层可关**；关掉哪层 → 哪层的系数变成恒等）。 */
const STROKE_FAR_SCALE = 0.55;
const BRIGHTNESS_FAR_SCALE = 0.45;
const BACK_DIM_SCALE = 0.6;

/** 渲染计划的输入。 */
export interface RenderPlanInput {
  /** 运行时素材包。 */
  readonly material: MaterialPackage;
  /** 帧号（全局）。 */
  readonly frame: number;
  /** 相机（**已经摆好位、已经施加镜像**）。 */
  readonly camera: THREE.PerspectiveCamera;
  /** 机位（世界坐标）。 */
  readonly cameraPose: CameraPose;
  /** 视口（像素）。 */
  readonly viewport: PlanViewport;
  /** 当前呈现参数。 */
  readonly presentation: ResolvedPresentation;
  /** 是否镜像。 */
  readonly mirror: boolean;
  /** 人偶（场景装配）。 */
  readonly figures: readonly FigureAssembly[];
}

/**
 * 算出一帧的**渲染计划**。
 *
 * @param input 输入
 * @returns 渲染计划
 */
export function buildRenderPlan(input: RenderPlanInput): RenderPlan {
  const { camera, cameraPose, viewport, presentation, figures } = input;
  camera.updateMatrixWorld();

  const cues = new Set<DepthCue>(presentation.depthCues);
  const hasPainter = cues.has('painter');
  const hasStroke = cues.has('stroke_width');
  const hasBrightness = cues.has('brightness');
  const hasBackDim = cues.has('back_dim');

  const cameraForward = new THREE.Vector3(
    cameraPose.target.x - cameraPose.position.x,
    cameraPose.target.y - cameraPose.position.y,
    cameraPose.target.z - cameraPose.position.z,
  ).normalize();

  const fovYRad = (camera.fov * Math.PI) / 180;

  interface Raw {
    readonly item: FigureDrawItem;
    readonly memberId: string;
    readonly depth: number;
    readonly memberDim: number;
  }

  const raws: Raw[] = [];
  const members: PlannedMember[] = [];
  const joints: PlannedJoint[] = [];

  for (const figure of figures) {
    const items = figure.collectDrawItems();
    if (items.length === 0) continue;

    members.push({
      memberId: figure.memberId,
      facing: figure.facing,
      // ⚠️ **8 点方位文案只由 facing 决定** → **不随镜像改变**（它描述舞台方位）。
      facingLabel: facingToPoints(figure.facing),
      root: figure.root,
    });

    // 关节的屏幕坐标（**无 WebGL 路径**）。
    for (const [index, position] of figure.jointPositions.entries()) {
      if (position === undefined) continue;
      const name = figure.jointNames[index] ?? '';
      const projected = projectPoint(camera, viewport, position);
      joints.push({
        memberId: figure.memberId,
        jointName: name,
        side: sideOfJoint(name),
        x: projected.x,
        y: projected.y,
        visible: projected.visible,
        depth: cameraDepth(camera, position),
      });
    }

    // 成员级的「背向压暗」：**相机看到的是背面**（身体前方与视线同向）→ 压暗。
    const memberDim = memberBackDim(figure.facing, cameraForward, hasBackDim);

    for (const item of items) {
      const midpoint: Vec3 = {
        x: (item.from.x + item.to.x) / 2,
        y: (item.from.y + item.to.y) / 2,
        z: (item.from.z + item.to.z) / 2,
      };
      raws.push({
        item,
        memberId: figure.memberId,
        depth: cameraDepth(camera, midpoint),
        memberDim,
      });
    }
  }

  // 深度的相对位置（0 = 最近，1 = 最远）。
  let minDepth = Number.POSITIVE_INFINITY;
  let maxDepth = Number.NEGATIVE_INFINITY;
  for (const raw of raws) {
    if (raw.depth < minDepth) minDepth = raw.depth;
    if (raw.depth > maxDepth) maxDepth = raw.depth;
  }
  const span = maxDepth - minDepth;

  // ⚠️ **画家算法**（第一层）：远的**先画** → 排序后 order 小的先画。
  //   ⚠️ 它**只影响 `order`**（颜色 / 线宽 / 明度 / 压暗系数**逐位不变**）→
  //   WebGL 路径里遮挡由**深度缓冲**接管 → **这一层没有独立的像素级效果**（审计 AH2）。
  const ordered = hasPainter ? [...raws].sort((a, b) => b.depth - a.depth) : raws;

  const items: PlannedItem[] = [];
  const draws: PlannedDraw[] = [];

  for (const [index, raw] of ordered.entries()) {
    const item = raw.item;
    const normalized = span > 1e-9 ? (raw.depth - minDepth) / span : 0;

    // 第二层：**随深度变线宽**（绝对 px 的基准来自呈现参数）。
    const strokeScale = hasStroke ? lerp(1, STROKE_FAR_SCALE, normalized) : 1;
    const strokeWidthPx = presentation.strokeWidthPx * strokeScale;

    // 第三层：**明度**（远的更暗）。
    const brightness = hasBrightness ? lerp(1, BRIGHTNESS_FAR_SCALE, normalized) : 1;

    // 第四层：**背向压暗**（成员级 × 逐件级）。
    const partDim = hasBackDim
      ? lerp(1, BACK_DIM_SCALE, Math.max(0, dotAxis(item.axis, cameraForward)))
      : 1;
    const dim = raw.memberDim * partDim;

    const color = scaleColor(item.baseColor, brightness * dim);

    // 骨段的**世界半径**：
    //   · **骨架骨（线段）** → 由**绝对 px** 的线宽与该骨段的深度**反算**
    //     → 画出来的像素宽度**就是**那条线宽（与视口比例无关）；
    //   · **剪影粗骨** → 是「身体」，半径是**米制**的（肢体半径），**不**跟着线宽层变。
    const isSkeletonBone = item.kind === 'skeleton_bone';
    const pixelsPerWorld = 1 / worldPerPixel(raw.depth, fovYRad, viewport.height);
    const radiusM = isSkeletonBone
      ? (strokeWidthPx / 2) * worldPerPixel(raw.depth, fovYRad, viewport.height)
      : item.radiusM;
    const drawnWidthPx = isSkeletonBone ? strokeWidthPx : 2 * radiusM * pixelsPerWorld;

    const planned: PlannedItem = {
      id: item.id,
      memberId: raw.memberId,
      kind: item.kind,
      jointName: item.jointName,
      parentJointName: item.parentJointName,
      side: item.side,
      order: index,
      depth: raw.depth,
      strokeWidthPx: drawnWidthPx,
      radiusM,
      brightness,
      dim,
      color,
      from: item.from,
      to: item.to,
    };
    items.push(planned);

    const from = projectPoint(camera, viewport, item.from);
    const to = projectPoint(camera, viewport, item.to);
    if (isSkeletonBone || item.kind === 'silhouette_bone') {
      draws.push({
        kind: 'line',
        id: item.id,
        order: index,
        color,
        strokeWidthPx: drawnWidthPx,
        x1: from.x,
        y1: from.y,
        x2: to.x,
        y2: to.y,
      });
    } else if (item.kind === 'head') {
      draws.push({
        kind: 'ellipse',
        id: item.id,
        order: index,
        color,
        rxPx: item.radiusXm * pixelsPerWorld,
        ryPx: item.radiusYm * pixelsPerWorld,
        x: to.x,
        y: to.y,
      });
    } else {
      draws.push({
        kind: 'disc',
        id: item.id,
        order: index,
        color,
        radiusPx: item.radiusM * pixelsPerWorld,
        x: to.x,
        y: to.y,
      });
    }
  }

  return {
    frame: input.frame,
    camera: cameraPose,
    viewport,
    mirror: input.mirror,
    depthCues: presentation.depthCues,
    members,
    items,
    joints,
    draws,
  };
}

/**
 * 关节的左右侧（**按名字前缀** —— 与 figure.ts 同一口径）。
 *
 * @param name 关节名
 * @returns left / right / center
 */
function sideOfJoint(name: string): 'left' | 'right' | 'center' {
  if (name.startsWith('l_')) return 'left';
  if (name.startsWith('r_')) return 'right';
  return 'center';
}

/**
 * 成员级的「背向压暗」系数。
 *
 * ⚠️ **口径（本项目登记）**：相机看到的是**背面**（身体前方与相机视线**同向**）→ 压暗；
 *   看到正面 → 不压暗。→ 这是**逐成员**的（不是逐件的）。
 *   ⚠️ **「背向压暗」是**两级**的**（第三十六轮 · 审计 **AH6** 定稿）：
 *   **成员级**（本函数）= **真背向**；**逐件级**（`dotAxis`）= 「该骨段**指向视线深处**」
 *   → 层名保留，但**逐件级的语义不是「那一件是背面」**。
 *
 * @param facing 朝向角（弧度）
 * @param cameraForward 相机的视线方向（单位向量）
 * @param enabled 背向压暗这一层是否**开着**
 * @returns 压暗系数（1 = 不压暗）
 */
function memberBackDim(facing: number, cameraForward: THREE.Vector3, enabled: boolean): number {
  if (!enabled) return 1;
  const forward = new THREE.Vector3(Math.sin(facing), 0, Math.cos(facing));
  return lerp(1, BACK_DIM_SCALE, Math.max(0, forward.dot(cameraForward)));
}

/**
 * 骨段方向与视线方向的点积（> 0 = 伸向屏幕深处）。
 *
 * ⚠️ **逐件级的语义**（第三十六轮 · 审计 **AH6** 定稿）：判据是「**该骨段指向视线深处**」，
 *   **不是**「那一件是背面」→ 在 `front` 档（看正面）也可能有**很小的**逐件压暗。
 *
 * @param axis 骨段方向（单位向量）
 * @param cameraForward 视线方向（单位向量）
 * @returns 点积
 */
function dotAxis(axis: Vec3, cameraForward: THREE.Vector3): number {
  return axis.x * cameraForward.x + axis.y * cameraForward.y + axis.z * cameraForward.z;
}

/**
 * 线性插值。
 *
 * @param from 起点
 * @param to 终点
 * @param t 参数（0 ~ 1）
 * @returns 插值结果
 */
function lerp(from: number, to: number, t: number): number {
  return from + (to - from) * t;
}

/**
 * 相机空间深度（米；**越大越远**）。
 *
 * @param camera 相机
 * @param point 世界坐标
 * @returns 深度
 */
function cameraDepth(camera: THREE.PerspectiveCamera, point: Vec3): number {
  const view = new THREE.Vector3(point.x, point.y, point.z).applyMatrix4(camera.matrixWorldInverse);
  return -view.z;
}

/**
 * 某个深度上「一个像素等于多少米」（**视口高度**决定）。
 *
 * @param depth 深度（米）
 * @param fovYRad 垂直视场角（弧度）
 * @param viewportHeight 视口高度（像素）
 * @returns 每像素对应的世界长度（米）
 */
function worldPerPixel(depth: number, fovYRad: number, viewportHeight: number): number {
  if (depth <= 1e-6 || viewportHeight <= 0) return 0;
  return (2 * depth * Math.tan(fovYRad / 2)) / viewportHeight;
}

/**
 * 世界坐标 → 屏幕坐标（**像素**；左上原点）。
 *
 * @param camera 相机（**已经施加镜像** → 坐标自动是镜像后的）
 * @param viewport 视口
 * @param point 世界坐标
 * @returns 屏幕坐标 + 是否可见
 */
function projectPoint(
  camera: THREE.PerspectiveCamera,
  viewport: PlanViewport,
  point: Vec3,
): { x: number; y: number; visible: boolean } {
  const vector = new THREE.Vector3(point.x, point.y, point.z).project(camera);
  return {
    x: (vector.x * 0.5 + 0.5) * viewport.width,
    y: (-vector.y * 0.5 + 0.5) * viewport.height,
    visible: vector.z >= -1 && vector.z <= 1,
  };
}

/**
 * 给颜色乘一个系数（**基色来自调色板**，本函数只做缩放 → 不写死任何色值）。
 *
 * @param hex 基色（hex）
 * @param factor 系数（0 ~ 1）
 * @returns 缩放后的颜色（hex）
 */
function scaleColor(hex: string, factor: number): string {
  const color = new THREE.Color(hex);
  color.multiplyScalar(factor);
  // ⚠️ three 的 `getHexString()` **不带 `#`** → 补上（否则下游 `Color.set()` 认不出来）。
  return `#${color.getHexString()}`;
}
