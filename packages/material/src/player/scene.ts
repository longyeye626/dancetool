/**
 * **场景装配** —— three.js 的场景 / 相机 / 灯光 / 地面投影 + 人偶。
 *
 * ⚠️ **装配层与 WebGL 渲染器解耦**（T08 的核心决定）：
 *   本模块**只**产出 three.js 的**对象图**（`Scene` / `Camera` / `Mesh`）——
 *   **不创建 WebGL 上下文**、**不碰 DOM** → 单测（Node、无 WebGL）**照常能装配**。
 *   → 「真正出画」是 **T09** 的活（`renderAt` 出画 + 相机 6 模式 + 深度线索多层）。
 *
 * ⚠️ **相机**：这里只给**默认机位**（舞台前方 +Z 朝 -Z 看 = `front` 档）。
 *   **六种机位的摆位属 T09**（`实施方案.md` §4.5 的相机表）—— 本棒**只登记**档位。
 *
 * ⚠️ **颜色全部来自 `resolvePresentation`**（`AGENTS.md` §4 / R8）：本模块**不写死色值**。
 */
import * as THREE from 'three';

import type { Material as MaterialPackage } from '@material/material/core/model';

import {
  createFigure,
  resolveFigureForm,
  type FigureAssembly,
  type FigureMaterials,
} from './figure.js';
import type { ResolvedPresentation } from './presentation.js';

/**
 * **场景装配**（一个 `Material` → 一棵 three.js 对象图）。
 */
export interface SceneAssembly {
  /** three.js 场景。 */
  readonly scene: THREE.Scene;
  /** 默认相机（**六种机位的摆位属 T09**）。 */
  readonly camera: THREE.PerspectiveCamera;
  /** 场景根节点（人偶与地面投影都在它下面）。 */
  readonly root: THREE.Group;
  /** 人偶（**只有 full 轨成员有**；root 轨成员只存走位与朝向 → 没有 3D 人偶）。 */
  readonly figures: readonly FigureAssembly[];
  /** 共享材质（颜色来自呈现参数）。 */
  readonly materials: FigureMaterials;
  /**
   * 更新到某一帧（**由 `t` 推导**；无累加）。
   *
   * @param frame 全局帧号
   * @param presentation 当前呈现参数
   */
  update(frame: number, presentation: ResolvedPresentation): void;
  /**
   * 应用新的呈现参数（换主题 / 换人偶形态 / 关投影 …）。
   *
   * @param presentation 新的呈现参数
   */
  applyPresentation(presentation: ResolvedPresentation): void;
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

/** 默认机位（`front` 档：舞台**前方** +Z，朝 -Z 看）。 */
const DEFAULT_CAMERA_POSITION = { x: 0, y: 1.05, z: 3 };
/** 默认机位的注视点（人偶躯干高度）。 */
const DEFAULT_CAMERA_TARGET = { x: 0, y: 0.9, z: 0 };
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

  const camera = new THREE.PerspectiveCamera(50, 1, 0.1, 100);
  camera.position.set(DEFAULT_CAMERA_POSITION.x, DEFAULT_CAMERA_POSITION.y, DEFAULT_CAMERA_POSITION.z);
  camera.lookAt(DEFAULT_CAMERA_TARGET.x, DEFAULT_CAMERA_TARGET.y, DEFAULT_CAMERA_TARGET.z);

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

  // 共享材质（**颜色来自呈现参数**；换主题时只改颜色，不重建几何体）。
  const materials: FigureMaterials = {
    left: new THREE.MeshLambertMaterial({ color: presentation.colors.left }),
    right: new THREE.MeshLambertMaterial({ color: presentation.colors.right }),
    center: new THREE.MeshLambertMaterial({ color: presentation.colors.figure }),
    highlight: new THREE.MeshLambertMaterial({ color: presentation.colors.highlight }),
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
  });
  const shadows: THREE.Object3D[] = [];
  for (const figure of figures) {
    const disc = new THREE.Mesh(shadowGeometry, shadowMaterial);
    disc.name = `ground-shadow:${figure.memberId}`;
    disc.rotation.x = -Math.PI / 2;
    disc.position.y = 0.002;
    root.add(disc);
    shadows.push(disc);
  }

  /**
   * 按呈现参数切换可见性（人偶形态 / 地面投影）。
   */
  function applyForm(next: ResolvedPresentation): void {
    // ⚠️ **形态可见性走唯一实现**（审计 AD1 · P2）：`figure.ts` 的每帧更新用同一份口径
    //   → 不会出现「形态切换只生效一半」（关节球 / 小圆头 / 头每帧被覆写回来）。
    const form = resolveFigureForm(next.figure);
    for (const figure of figures) {
      for (const bone of figure.silhouetteBones) if (bone !== undefined) bone.visible = form.silhouette;
      for (const bone of figure.skeletonBones) if (bone !== undefined) bone.visible = form.skeleton;
      for (const ball of figure.jointBalls) if (ball !== undefined) ball.visible = form.silhouette;
      for (const cap of figure.endCaps) if (cap !== undefined) cap.visible = form.silhouette;
      // ⚠️ 头属于**剪影**几何 → `skeleton` 形态**不画头**（审计 AD1 的验收判据）。
      if (figure.head !== undefined) figure.head.visible = form.silhouette;
    }
    for (const [index, disc] of shadows.entries()) {
      const figure = figures[index];
      // ⚠️ **与「成员是否入场」合取**（审计 AD2 · P2）：未入场的成员**不画任何东西**
      //   （含地面投影）—— 否则舞台原点上会出现一个「幽灵成员」。
      disc.visible = next.groundShadow && figure !== undefined && figure.present;
    }
  }

  applyForm(presentation);

  const assembly: SceneAssembly = {
    scene,
    camera,
    root,
    figures,
    materials,
    update(frame: number, next: ResolvedPresentation): void {
      // 先推进人偶（`figure.update()` 会更新 `figure.present`）→ 再据此决定投影的可见性。
      for (const figure of figures) figure.update(frame, next);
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
      (materials.left as THREE.MeshLambertMaterial).color.set(next.colors.left);
      (materials.right as THREE.MeshLambertMaterial).color.set(next.colors.right);
      (materials.center as THREE.MeshLambertMaterial).color.set(next.colors.figure);
      (materials.highlight as THREE.MeshLambertMaterial).color.set(next.colors.highlight);
      (hemisphere as THREE.HemisphereLight).color.set(next.colors.figure);
      (hemisphere as THREE.HemisphereLight).groundColor.set(next.colors.groundShadow);
      (key as THREE.DirectionalLight).color.set(next.colors.figure);
      (shadowMaterial as THREE.MeshBasicMaterial).color.set(next.colors.groundShadow);
      applyForm(next);
    },
    setViewport(width: number, height: number): void {
      if (width <= 0 || height <= 0) return;
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
    },
    dispose(): void {
      for (const figure of figures) figure.dispose();
      shadowGeometry.dispose();
      shadowMaterial.dispose();
      materials.left.dispose();
      materials.right.dispose();
      materials.center.dispose();
      materials.highlight.dispose();
    },
  };

  return assembly;
}
