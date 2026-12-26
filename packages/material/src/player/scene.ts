/**
 * **场景装配** —— three.js 的场景 / 相机 / 灯光 / 地面投影 + 人偶。
 *
 * ⚠️ **装配层与 WebGL 渲染器解耦**（T08 的核心决定）：
 *   本模块**只**产出 three.js 的**对象图**（`Scene` / `Camera` / `Mesh`）——
 *   **不创建 WebGL 上下文**、**不碰 DOM** → 单测（Node、无 WebGL）**照常能装配**。
 *
 * ⚠️ **相机六档位**（T09）：本模块负责把**机位**（`camera.ts` 算出来的）摆到 three.js 的相机上，
 *   并施加**镜像**（翻转投影矩阵的 x → 画面左右对调，**数据不动**）。
 *
 * ⚠️ **颜色全部来自 `resolvePresentation`**（`AGENTS.md` §4 / R8）：本模块**不写死色值**。
 */
import * as THREE from 'three';

import type { Material as MaterialPackage } from '@material/material/core/model';

import { CAMERA_FOV_DEG, type CameraPose } from './camera.js';
import {
  createFigure,
  type FigureAssembly,
  type FigureMaterials,
} from './figure.js';
import type { ResolvedPresentation } from './presentation.js';
import { buildRenderPlan, type PlanViewport, type RenderPlan } from './render-plan.js';
import type { InterpolationMode } from './transport.js';

/**
 * **场景装配**（一个 `Material` → 一棵 three.js 对象图）。
 */
export interface SceneAssembly {
  /** three.js 场景。 */
  readonly scene: THREE.Scene;
  /** 相机（**六档位的摆位由 `setCameraPose` 施加**）。 */
  readonly camera: THREE.PerspectiveCamera;
  /** 场景根节点（人偶与地面投影都在它下面）。 */
  readonly root: THREE.Group;
  /** 人偶（**只有 full 轨成员有**；root 轨成员只存走位与朝向 → 没有 3D 人偶）。 */
  readonly figures: readonly FigureAssembly[];
  /** 共享基色（颜色来自呈现参数）。 */
  readonly materials: FigureMaterials;
  /**
   * 更新到某一帧（**由 `t` 推导**；无累加）。
   *
   * @param frame 全局帧号
   * @param presentation 当前呈现参数
   * @param options 插值（`fraction` = 帧内小数部分；`interpolation` = **`transport.interpolation`**）
   */
  update(
    frame: number,
    presentation: ResolvedPresentation,
    options?: { readonly fraction?: number; readonly interpolation?: InterpolationMode },
  ): void;
  /**
   * 应用新的呈现参数（换主题 / 换人偶形态 / 关投影 …）。
   *
   * @param presentation 新的呈现参数
   */
  applyPresentation(presentation: ResolvedPresentation): void;
  /**
   * 摆位相机（**六档位**）并施加**镜像**。
   *
   * ⚠️ **镜像 = 翻转投影矩阵的 x** → 画面左右对调，而**数据、颜色、8 点文案都不动**
   *   （`AGENTS.md` §9：颜色**始终**标记解剖学左右；8 点方位描述的是**舞台方位**）。
   *
   * @param pose 机位
   * @param mirror 是否镜像
   */
  setCameraPose(pose: CameraPose, mirror: boolean): void;
  /**
   * 算出一帧的**渲染计划**（**纯计算**；无 WebGL 也能拿到）。
   *
   * @param frame 全局帧号
   * @param presentation 当前呈现参数
   * @param mirror 是否镜像
   * @param cameraPose 机位
   * @param viewport 视口（像素）
   * @returns 渲染计划
   */
  buildPlan(
    frame: number,
    presentation: ResolvedPresentation,
    mirror: boolean,
    cameraPose: CameraPose,
    viewport: PlanViewport,
  ): RenderPlan;
  /**
   * 把渲染计划**执行**到场景上（颜色 / 线宽 / 画家序）。
   *
   * @param plan 渲染计划
   */
  applyPlan(plan: RenderPlan): void;
  /**
   * 设置视口尺寸（**像素**）→ 相机的宽高比。
   *
   * @param width 宽（像素）
   * @param height 高（像素）
   */
  setViewport(width: number, height: number): void;
  /** 释放几何体与材质。 */
  dispose(): void;
}

/** 地面投影圆盘的半径（米）。 */
const GROUND_SHADOW_RADIUS = 0.42;

/**
 * 装配场景。
 *
 * @param material 运行时素材包（读包路径的产物）
 * @param presentation 呈现参数（颜色 / 形态 / 投影）
 * @returns 场景装配
 */
export function createSceneAssembly(
  material: MaterialPackage,
  presentation: ResolvedPresentation,
): SceneAssembly {
  const scene = new THREE.Scene();
  // ⚠️ 背景 `none`（R13：默认视觉 = 极简人偶剪影，背景不画）→ 场景**不设背景**，
  //   由宿主决定页面底色（`blur` 模式也是宿主提供模糊底图）。
  scene.background = null;

  const root = new THREE.Group();
  root.name = 'dance-root';
  scene.add(root);

  const camera = new THREE.PerspectiveCamera(CAMERA_FOV_DEG, 1, 0.1, 100);

  // 灯光：颜色**来自调色板**（不写死）。
  const hemisphere = new THREE.HemisphereLight(
    presentation.colors.figure,
    presentation.colors.groundShadow,
    1.1,
  );
  hemisphere.name = 'light:hemisphere';
  scene.add(hemisphere);
  const key = new THREE.DirectionalLight(presentation.colors.figure, 0.8);
  key.name = 'light:key';
  key.position.set(2, 3.5, 4);
  scene.add(key);

  // 共享**基色**（颜色来自呈现参数；换主题时只改颜色，不重建几何体）。
  const materials: FigureMaterials = {
    left: new THREE.Color(presentation.colors.left),
    right: new THREE.Color(presentation.colors.right),
    center: new THREE.Color(presentation.colors.figure),
    highlight: new THREE.Color(presentation.colors.highlight),
  };

  // 人偶：**只有 full 轨成员**有 3D 人偶（root 轨只存走位与朝向）。
  const figures: FigureAssembly[] = [];
  for (const track of material.tracks) {
    if (track.kind !== 'full') continue;
    const figure = createFigure(track, materials);
    root.add(figure.group);
    figures.push(figure);
  }

  // 地面投影：每个成员脚下一个**淡**圆盘（`AGENTS.md` §4.7：背景 = none + 淡地面投影）。
  const shadowGeometry = new THREE.CircleGeometry(GROUND_SHADOW_RADIUS, 24);
  const shadowMaterial = new THREE.MeshBasicMaterial({
    color: presentation.colors.groundShadow,
    transparent: true,
    opacity: 0.35,
    depthWrite: false,
    // ⚠️ **必须 `DoubleSide`**（审计 **AH1 · P2**）：
    //   镜像是**翻转投影矩阵的 x** 实现的（见 `applyProjection()`）→ 屏幕上的
    //   **三角形缠绕方向会反过来** → three.js 的默认值 `FrontSide` 会把圆盘
    //   **背面剔除** → **镜像视图里脚下的淡圆盘消失**，而且**不报错**。
    //   与 `figure.ts` 里人偶材质必须 `DoubleSide` 是**同一个原因**（同一处镜像机制）。
    side: THREE.DoubleSide,
  });
  const shadows: THREE.Object3D[] = [];
  for (const figure of figures) {
    const disc = new THREE.Mesh(shadowGeometry, shadowMaterial);
    disc.name = `ground-shadow:${figure.memberId}`;
    disc.rotation.x = -Math.PI / 2;
    disc.position.y = 0.002;
    // ⚠️ 地面投影**画在人偶之前**（它在最下面）。
    disc.renderOrder = -1;
    root.add(disc);
    shadows.push(disc);
  }

  // ⚠️ **镜像状态**：投影矩阵一旦被 `updateProjectionMatrix()` 重算就会**丢掉翻转** → 记下来。
  let mirrorEnabled = false;

  /**
   * 重算投影矩阵并**施加镜像**。
   *
   * ⚠️ **为什么翻转的是投影矩阵而不是「把世界坐标的 x 取反」**：
   *   翻转投影矩阵只翻转**画面**，**数据一个字都不动** → 颜色仍然标记解剖学左右、
   *   8 点方位文案不变、`facing` 不变（`AGENTS.md` §9 的三条口径一次满足）。
   *   ⚠️ 代价：屏幕上的**三角形缠绕方向会反过来** → 人偶材质必须是 `DoubleSide`
   *   （否则整个人偶会被**剔掉**，而且**不报错**）。
   */
  function applyProjection(): void {
    camera.updateProjectionMatrix();
    if (mirrorEnabled) {
      const elements = camera.projectionMatrix.elements;
      elements[0] = -elements[0];
    }
    camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert();
  }

  /**
   * 按呈现参数切换可见性（人偶形态 / 地面投影）。
   */
  function applyForm(next: ResolvedPresentation): void {
    // ⚠️ **可见性判定收敛成一份**（审计 **AE9 · P3**）：形态 / 简化 / 置信度三件事
    //   **只在 `figure.ts` 里判一次**（`resolveFigureVisibility`）→ 这里**不再各写一套条件**
    //   （旧实现：`applyForm()` 只看形态、`update()` 还看简化与置信度 → 中间态，且不报错）。
    for (const figure of figures) figure.applyForm(next);
    for (const [index, disc] of shadows.entries()) {
      const figure = figures[index];
      // ⚠️ **与「成员是否入场」合取**（审计 AD2 · P2）：未入场的成员**不画任何东西**
      //   （含地面投影）—— 否则舞台原点上会出现一个「幽灵成员」。
      disc.visible = next.groundShadow && figure !== undefined && figure.present;
    }
  }

  applyForm(presentation);
  applyProjection();

  const assembly: SceneAssembly = {
    scene,
    camera,
    root,
    figures,
    materials,
    update(
      frame: number,
      next: ResolvedPresentation,
      options?: { readonly fraction?: number; readonly interpolation?: InterpolationMode },
    ): void {
      // 先推进人偶（`figure.update()` 会更新 `figure.present`）→ 再据此决定投影的可见性。
      for (const figure of figures) figure.update(frame, next, options);
      // 地面投影跟随成员的走位（水平投影 = 髋部的 x / z）。
      for (const [index, figure] of figures.entries()) {
        const disc = shadows[index];
        if (disc === undefined) continue;
        // ⚠️ **未入场 → 投影也不可见**（审计 AD2 · P2）：`start_index > 0` 的成员在出场前
        //   **不能**在舞台原点留下一个淡圆盘（出场后再「跳」到脚下 = 凭空多出一个人）。
        disc.visible = next.groundShadow && figure.present;
        if (!figure.present) continue;
        const node = figure.rootNode;
        if (node === undefined) continue;
        disc.position.x = node.position.x;
        disc.position.z = node.position.z;
      }
    },
    applyPresentation(next: ResolvedPresentation): void {
      materials.left.set(next.colors.left);
      materials.right.set(next.colors.right);
      materials.center.set(next.colors.figure);
      materials.highlight.set(next.colors.highlight);
      hemisphere.color.set(next.colors.figure);
      hemisphere.groundColor.set(next.colors.groundShadow);
      key.color.set(next.colors.figure);
      shadowMaterial.color.set(next.colors.groundShadow);
      applyForm(next);
    },
    setCameraPose(pose: CameraPose, mirror: boolean): void {
      camera.position.set(pose.position.x, pose.position.y, pose.position.z);
      camera.up.set(pose.up.x, pose.up.y, pose.up.z);
      camera.lookAt(pose.target.x, pose.target.y, pose.target.z);
      mirrorEnabled = mirror;
      applyProjection();
    },
    buildPlan(
      frame: number,
      next: ResolvedPresentation,
      mirror: boolean,
      cameraPose: CameraPose,
      viewport: PlanViewport,
    ): RenderPlan {
      return buildRenderPlan({
        material,
        frame,
        camera,
        cameraPose,
        viewport,
        presentation: next,
        mirror,
        figures,
      });
    },
    applyPlan(plan: RenderPlan): void {
      // ⚠️ **画家序**：`renderOrder` 小的**先画** → 远的先画（画家算法）。
      for (const item of plan.items) {
        const figure = figures.find((entry) => entry.memberId === item.memberId);
        if (figure === undefined) continue;
        const mesh = figure.getMesh(item.id);
        if (mesh === undefined) continue;
        mesh.renderOrder = item.order;
        const material = mesh.material as THREE.MeshLambertMaterial;
        material.color.set(item.color);
        // ⚠️ **线宽是绝对 px**：骨段的**世界半径**由渲染计划按 px 与深度反算 → 这里只执行。
        if (item.kind === 'silhouette_bone' || item.kind === 'skeleton_bone') {
          mesh.scale.x = item.radiusM;
          mesh.scale.z = item.radiusM;
        }
      }
    },
    setViewport(width: number, height: number): void {
      if (width <= 0 || height <= 0) return;
      camera.aspect = width / height;
      applyProjection();
    },
    dispose(): void {
      for (const figure of figures) figure.dispose();
      shadowGeometry.dispose();
      shadowMaterial.dispose();
    },
  };

  return assembly;
}
