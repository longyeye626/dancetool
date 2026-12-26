/**
 * **人偶剪影** —— 极简胶囊体（`AGENTS.md` §9 的渲染清单 + `实施方案.md` §4.7）。
 *
 * ⚠️ **关节层级完全来自包内**（`AGENTS.md` §3.2「不能硬编码在渲染器里」）：
 *   节点的父子关系由 `skeleton.joint_parents` 决定 → **改包里的父关节，装配跟着变**。
 *
 * ⚠️ **降级依赖包内的语义**：`skeleton.joint_roles` 决定「哪个是头 / 哪个是手 / 哪个是脚」，
 *   渲染器**不按关节名硬编码角色**；只有**左右**按 `l_` / `r_` 前缀判定
 *   （那是 `AGENTS.md` §6 的命名约定 —— 包内的 `joint_roles` 只分角色、**不分左右**）。
 *
 * ⚠️ **姿态更新全部由 `t` 推导**（`AGENTS.md` §9）：每帧位姿 = **直接赋值** → **没有**累加。
 *
 * ⚠️ **颜色只来自 `resolvePresentation`**（`AGENTS.md` §4）：本文件**不写死任何色值 / 线宽**。
 *
 * ⚠️ **可见性判定只有一份**（审计 **AE9 · P3**）：`applyForm()` 与 `update()` **都调**
 *   `resolveOmittedFlags()`（`pose.ts`）→ 两处**不可能分叉**（不再有「上一帧的标记」）。
 */
import * as THREE from 'three';

import type { FullTrackView, Vec3 } from '@material/material/core/model';

import type { ResolvedPresentation } from './presentation.js';
import { resolveOmittedFlags, samplePose, sideOf, type JointSide, type PoseSample } from './pose.js';
import type { InterpolationMode } from './transport.js';
import type { FigureForm } from './view-state.js';

/**
 * **人偶形态的几何可见性**（`silhouette` / `skeleton` / `both` → 画哪些几何）。
 *
 * ⚠️ **单一真相源**（审计 AD1 · P2）：`figure.ts` 的每帧更新与 `scene.ts` 的形态切换
 *   **必须用同一份口径** —— 否则「形态切换只生效一半」（关节球 / 小圆头 / 头每帧被覆写回来）。
 *
 * | 形态 | 剪影几何（粗骨 + 关节球 + 小圆头 + 头） | 骨架几何（细骨） |
 * |---|---|---|
 * | `silhouette` | 画 | 不画 |
 * | `skeleton` | **不画** | 画 |
 * | `both` | 画 | 画 |
 *
 * ⚠️ **`skeleton` 形态不画头**（审计 AD1 的验收判据）：`skeleton` 是**省绘制**的降级形态
 *   （低端机）→ 头部的椭圆体、关节球、手脚小圆头**全部不画**，只留细骨架。
 */
export interface FigureFormVisibility {
  /** 剪影几何（粗骨 / 关节球 / 小圆头 / 头）是否画。 */
  readonly silhouette: boolean;
  /** 骨架几何（细骨）是否画。 */
  readonly skeleton: boolean;
}

/**
 * 解析人偶形态的可见性（**唯一实现** —— `figure.ts` 与 `scene.ts` 共用）。
 *
 * @param form 人偶形态
 * @returns 各套几何是否可见
 */
export function resolveFigureForm(form: FigureForm): FigureFormVisibility {
  return {
    silhouette: form === 'silhouette' || form === 'both',
    skeleton: form === 'skeleton' || form === 'both',
  };
}

/**
 * **可见性判定**（形态 + 简化 + 置信度）—— **唯一实现**（审计 **AE9 · P3**）。
 *
 * ⚠️ **为什么要有它**（审计 AE9）：`scene.ts` 的 `applyForm()` 与 `figure.ts` 的 `update()`
 *   曾经对**同一批 `visible`** 各写一套条件 —— 形态统一了，**简化 / 置信度没统一**
 *   → 两次调用之间存在一个**中间态**（关节球 / 小圆头可能被画出来，且**不报错**）。
 * → 现在**判定收敛成一份**：两处都调它 → 不可能再分叉。
 *
 * | 几何 | 可见条件 |
 * |---|---|
 * | 剪影粗骨 | 形态画剪影 |
 * | 骨架细骨 | 形态画骨架 |
 * | 关节球 | 形态画剪影 **且** 该关节未被「少关节绘制」省略 |
 * | 手 / 脚小圆头 | 形态画剪影 **且** 非「简化人偶」**且** 该关节未被省略 |
 * | 头（椭圆） | 形态画剪影 **且** 头未被省略 |
 */
export interface FigureVisibility {
  /** 剪影粗骨是否画。 */
  readonly silhouette: boolean;
  /** 骨架细骨是否画。 */
  readonly skeleton: boolean;
  /** 关节球是否画。 */
  readonly jointBalls: boolean;
  /** 手 / 脚小圆头是否画。 */
  readonly endCaps: boolean;
  /** 头（椭圆）是否画。 */
  readonly head: boolean;
}

/**
 * 解析可见性（**唯一实现** —— `figure.ts` 的 `update()` 与 `applyForm()` **都调它**）。
 *
 * @param form 形态可见性（`resolveFigureForm()` 的结果）
 * @param options 逐关节的两个降级开关（`simplified` = 简化人偶；`omitted` = 该关节被少关节绘制省略）
 * @returns 各套几何是否可见
 */
export function resolveFigureVisibility(
  form: FigureFormVisibility,
  options: { readonly simplified: boolean; readonly omitted: boolean },
): FigureVisibility {
  return {
    silhouette: form.silhouette,
    skeleton: form.skeleton,
    jointBalls: form.silhouette && !options.omitted,
    endCaps: form.silhouette && !options.simplified && !options.omitted,
    head: form.silhouette && !options.omitted,
  };
}

/**
 * 人偶用的**基色**（**由场景创建并共享**；颜色来自 `resolvePresentation`）。
 *
 * ⚠️ **每个几何体有自己的材质实例**（T09）：深度线索要**逐件**施加明度 / 背向压暗
 *   → 共享材质做不到（改一个颜色会波及全体）→ 每个 mesh 一份材质，基色从这里取。
 */
export interface FigureMaterials {
  /** 解剖学**左**（红系）。 */
  readonly left: THREE.Color;
  /** 解剖学**右**（蓝系）。 */
  readonly right: THREE.Color;
  /** 中性部件（躯干 / 头）。 */
  readonly center: THREE.Color;
  /** 低置信度高亮。 */
  readonly highlight: THREE.Color;
}

/**
 * **一个可绘制项的种类**（与 `render-plan.ts` 的 `PlannedItemKind` 一一对应）。
 */
export type FigureItemKind = 'silhouette_bone' | 'skeleton_bone' | 'joint_ball' | 'end_cap' | 'head';

/**
 * **一个可绘制项**（人偶侧；渲染计划据此算出深度、排序与颜色）。
 */
export interface FigureDrawItem {
  /** 稳定 id（= 几何体的 `name`；渲染计划与场景**靠它对齐** → 不会错位）。 */
  readonly id: string;
  /** 种类。 */
  readonly kind: FigureItemKind;
  /** 所属关节名。 */
  readonly jointName: string;
  /** 父关节名（没有则是 `null`）。 */
  readonly parentJointName: string | null;
  /** 左右侧（**按关节名前缀**判定；颜色**始终**标记解剖学左右）。 */
  readonly side: JointSide;
  /** 起点的世界坐标（米）；点状项 = 该关节坐标。 */
  readonly from: Vec3;
  /** 终点的世界坐标（米）；点状项 = 该关节坐标。 */
  readonly to: Vec3;
  /** **背向压暗**用的方向（单位向量；= 该骨段的延伸方向）。 */
  readonly axis: Vec3;
  /** 基色（hex；来自调色板）。 */
  readonly baseColor: string;
  /** 当前的世界半径（米）；骨段为 0（线宽由渲染计划按 px 反算）。 */
  readonly radiusM: number;
  /** 横向的世界半径（米）；只有头（椭圆）用到。 */
  readonly radiusXm: number;
  /** 纵向的世界半径（米）；只有头（椭圆）用到。 */
  readonly radiusYm: number;
  /** 该项所属关节是否**低置信度**（置信度高亮用）。 */
  readonly lowConfidence: boolean;
}

/**
 * 一个人偶（一个 full 轨成员）的装配结果。
 */
export interface FigureAssembly {
  /** 成员 id。 */
  readonly memberId: string;
  /** 该成员的根节点（**关节节点都在它下面**）。 */
  readonly group: THREE.Group;
  /** 关节节点（按 `skeleton.joint_names` 的顺序）。 */
  readonly jointNodes: readonly THREE.Object3D[];
  /** 关节名（按 `skeleton.joint_names` 的顺序）。 */
  readonly jointNames: readonly string[];
  /** 骨架的**根关节节点**（`joint_parents` 为 `null` 的那个；走位 = 它的水平位置）。 */
  readonly rootNode: THREE.Object3D | undefined;
  /** 剪影形态的骨骼（粗胶囊；按关节下标对齐，根关节为 `undefined`）。 */
  readonly silhouetteBones: readonly (THREE.Mesh | undefined)[];
  /** 骨架形态的骨骼（细；按关节下标对齐）。 */
  readonly skeletonBones: readonly (THREE.Mesh | undefined)[];
  /** 关节球（每个关节一个圆头）。 */
  readonly jointBalls: readonly (THREE.Mesh | undefined)[];
  /** 手 / 脚的小圆头（**简化人偶**时隐藏）。 */
  readonly endCaps: readonly (THREE.Mesh | undefined)[];
  /** 头（**椭圆**，随头旋转；没有 `head` 角色时为 `undefined`）。 */
  readonly head: THREE.Object3D | undefined;
  /** 该成员在当前帧**是否入场**（轨长覆盖不到这一帧 = 还没入场）。 */
  readonly present: boolean;
  /** 当前帧的**朝向角**（弧度；已归一化）。 */
  readonly facing: number;
  /** 当前帧的**走位**（地面投影，米）。 */
  readonly root: Vec3;
  /** 当前帧的**关节世界坐标**（米；按 `jointNames` 的顺序）。 */
  readonly jointPositions: readonly Vec3[];
  /**
   * 更新到某一帧的位姿（**由 `t` 推导**，无累加）。
   *
   * @param frame 全局帧号
   * @param presentation 当前呈现参数（决定简化 / 少关节绘制 / 置信度高亮）
   * @param options 插值（`fraction` = 帧内小数部分；`interpolation` = **`transport.interpolation`**）
   */
  update(
    frame: number,
    presentation: ResolvedPresentation,
    options?: { readonly fraction?: number; readonly interpolation?: InterpolationMode },
  ): void;
  /**
   * 应用新的呈现参数（**只改可见性**；位姿由 `update()` 负责）。
   *
   * ⚠️ **可见性与 `update()` 共用一份判定**（审计 AE9 · P3）→ 两处不可能分叉。
   *
   * @param presentation 新的呈现参数
   */
  applyForm(presentation: ResolvedPresentation): void;
  /**
   * 列出当前**可绘制**的项（**已按可见性过滤**）。
   *
   * @returns 可绘制项
   */
  collectDrawItems(): readonly FigureDrawItem[];
  /**
   * 按 id 取几何体（**渲染计划靠它把样式写回去** → id 不会错位）。
   *
   * @param id 几何体的 id（= `collectDrawItems()` 里的 `id`）
   * @returns 几何体（没有则是 `undefined`）
   */
  getMesh(id: string): THREE.Mesh | undefined;
  /**
   * 显示 / 隐藏整个成员。
   *
   * @param visible 是否可见
   */
  setVisible(visible: boolean): void;
  /** 释放几何体（材质由场景统一释放）。 */
  dispose(): void;
}

/** 头部的椭球半径（米）—— 归一化身高 1.70 m 的人体；**左-右宽 / 前后窄** = 椭圆。 */
const HEAD_RADIUS = { x: 0.095, y: 0.11, z: 0.085 };

/** 关节球相对肢体半径的比例。 */
const JOINT_BALL_SCALE = 1;

/** 手 / 脚小圆头相对肢体半径的比例（「小圆头收尾」）。 */
const END_CAP_SCALE = 0.55;

/** 骨架形态的骨骼半径相对肢体半径的比例（「细」）。 */
const SKELETON_BONE_SCALE = 0.3;

/**
 * **`both` 形态下剪影几何的不透明度**（onion-skin 对照）。
 *
 * ⚠️ **口径出处**：`实施方案.md` §4.7「`both` 的唯一视觉口径」（第三十八轮 · 审计 **AK1 · P2**）。
 * ⚠️ **只作用于 `both`**：`silhouette` 档的剪影几何**必须不透明**（R13 的默认视觉）。
 * ⚠️ **0.35 与地面投影同量级** —— 「淡到能透出体块里的细骨、又不至于看不见体块本身」。
 */
const BOTH_SILHOUETTE_OPACITY = 0.35;

/** 向上方向（把圆柱摆到骨头上用）。 */
const UP = new THREE.Vector3(0, 1, 0);

/**
 * 造一个人偶（一个 full 轨成员）。
 *
 * @param track 该成员的 full 轨
 * @param materials 共享基色（颜色来自 `resolvePresentation`）
 * @returns 人偶装配
 */
export function createFigure(track: FullTrackView, materials: FigureMaterials): FigureAssembly {
  const skeleton = track.skeleton;
  const names = skeleton.joint_names;
  const roles = skeleton.joint_roles;
  const parents = skeleton.joint_parents;

  const group = new THREE.Group();
  group.name = `figure:${track.memberId}`;

  // 关节节点：父子关系**完全**由包内的 joint_parents 决定。
  const jointNodes: THREE.Object3D[] = [];
  const parentIndex: number[] = [];
  for (const name of names) {
    const parentName = parents[name] ?? null;
    parentIndex.push(parentName === null ? -1 : names.indexOf(parentName));
    const node = new THREE.Object3D();
    node.name = `joint:${name}`;
    jointNodes.push(node);
  }
  for (let i = 0; i < names.length; i += 1) {
    const node = jointNodes[i];
    const parent = parentIndex[i];
    if (node === undefined || parent === undefined) continue;
    if (parent < 0) group.add(node);
    else jointNodes[parent]?.add(node);
  }

  /** 一个可绘制项的内部记录（几何体 + 它的基色与元信息）。 */
  interface MeshEntry {
    readonly id: string;
    readonly kind: FigureItemKind;
    readonly jointIndex: number;
    readonly parentJointIndex: number;
    readonly side: JointSide;
    readonly mesh: THREE.Mesh;
    readonly material: THREE.MeshLambertMaterial;
    baseColor: THREE.Color;
    lowConfidence: boolean;
  }

  const entries: MeshEntry[] = [];

  /**
   * 造一份几何体自己的材质（**每个 mesh 一份** —— 深度线索要逐件施加）。
   *
   * ⚠️ `side = DoubleSide`：镜像是靠**翻转投影矩阵的 x** 实现的 → 屏幕上的**缠绕方向会反过来**
   *   → 单面材质会把整个人偶**剔掉**（而且**不报错**）。
   *
   * @param color 基色
   * @returns 材质
   */
  function makeMaterial(color: THREE.Color): THREE.MeshLambertMaterial {
    return new THREE.MeshLambertMaterial({ color: color.clone(), side: THREE.DoubleSide });
  }

  /**
   * 取某一侧的基色。
   *
   * @param side 侧
   * @returns 基色
   */
  function baseColorOf(side: JointSide): THREE.Color {
    if (side === 'left') return materials.left;
    if (side === 'right') return materials.right;
    return materials.center;
  }

  // 骨骼：每个「有父关节」的关节一根（父 → 子），**挂在父节点下**。
  const boneGeometry = new THREE.CylinderGeometry(1, 1, 1, 12);
  const thinBoneGeometry = new THREE.CylinderGeometry(1, 1, 1, 6);
  const silhouetteBones: (THREE.Mesh | undefined)[] = [];
  const skeletonBones: (THREE.Mesh | undefined)[] = [];
  for (let i = 0; i < names.length; i += 1) {
    const parent = parentIndex[i];
    const name = names[i];
    if (parent === undefined || parent < 0 || name === undefined) {
      silhouetteBones.push(undefined);
      skeletonBones.push(undefined);
      continue;
    }
    const side = sideOf(name);
    const bone = new THREE.Mesh(boneGeometry, makeMaterial(baseColorOf(side)));
    bone.name = `silhouette-bone:${name}`;
    const thin = new THREE.Mesh(thinBoneGeometry, makeMaterial(baseColorOf(side)));
    thin.name = `skeleton-bone:${name}`;
    jointNodes[parent]?.add(bone);
    jointNodes[parent]?.add(thin);
    silhouetteBones.push(bone);
    skeletonBones.push(thin);
    entries.push({
      id: bone.name,
      kind: 'silhouette_bone',
      jointIndex: i,
      parentJointIndex: parent,
      side,
      mesh: bone,
      material: bone.material as THREE.MeshLambertMaterial,
      baseColor: baseColorOf(side).clone(),
      lowConfidence: false,
    });
    entries.push({
      id: thin.name,
      kind: 'skeleton_bone',
      jointIndex: i,
      parentJointIndex: parent,
      side,
      mesh: thin,
      material: thin.material as THREE.MeshLambertMaterial,
      baseColor: baseColorOf(side).clone(),
      lowConfidence: false,
    });
  }

  // 关节球 + 手/脚小圆头。
  const ballGeometry = new THREE.SphereGeometry(1, 12, 8);
  const capGeometry = new THREE.SphereGeometry(1, 10, 6);
  const jointBalls: (THREE.Mesh | undefined)[] = [];
  const endCaps: (THREE.Mesh | undefined)[] = [];
  for (let i = 0; i < names.length; i += 1) {
    const name = names[i];
    const role = name === undefined ? undefined : roles[name];
    const side = sideOf(name ?? '');
    const ball = new THREE.Mesh(ballGeometry, makeMaterial(baseColorOf(side)));
    ball.name = `joint-ball:${name ?? ''}`;
    jointNodes[i]?.add(ball);
    jointBalls.push(ball);
    entries.push({
      id: ball.name,
      kind: 'joint_ball',
      jointIndex: i,
      parentJointIndex: parentIndex[i] ?? -1,
      side,
      mesh: ball,
      material: ball.material as THREE.MeshLambertMaterial,
      baseColor: baseColorOf(side).clone(),
      lowConfidence: false,
    });
    if (role === 'hand' || role === 'foot') {
      const cap = new THREE.Mesh(capGeometry, makeMaterial(baseColorOf(side)));
      cap.name = `end-cap:${name ?? ''}`;
      jointNodes[i]?.add(cap);
      endCaps.push(cap);
      entries.push({
        id: cap.name,
        kind: 'end_cap',
        jointIndex: i,
        parentJointIndex: parentIndex[i] ?? -1,
        side,
        mesh: cap,
        material: cap.material as THREE.MeshLambertMaterial,
        baseColor: baseColorOf(side).clone(),
        lowConfidence: false,
      });
    } else {
      endCaps.push(undefined);
    }
  }

  // 头：**椭圆**（左-右宽 / 前后窄）且**随头旋转**（朝向线索 —— 纯骨架没有脸）。
  const headIndex = names.findIndex((name) => roles[name] === 'head');
  const headGeometry = new THREE.SphereGeometry(1, 16, 12);
  let head: THREE.Object3D | undefined;
  if (headIndex >= 0) {
    const mesh = new THREE.Mesh(headGeometry, makeMaterial(materials.center));
    // ⚠️ 椭球的形状**在创建时就定好**（不等到第一帧 update）——「头是椭圆」是**装配属性**。
    mesh.scale.set(HEAD_RADIUS.x, HEAD_RADIUS.y, HEAD_RADIUS.z);
    mesh.name = `head:${names[headIndex] ?? ''}`;
    jointNodes[headIndex]?.add(mesh);
    head = mesh;
    entries.push({
      id: mesh.name,
      kind: 'head',
      jointIndex: headIndex,
      parentJointIndex: parentIndex[headIndex] ?? -1,
      side: sideOf(names[headIndex] ?? ''),
      mesh,
      material: mesh.material as THREE.MeshLambertMaterial,
      baseColor: materials.center.clone(),
      lowConfidence: false,
    });
  }

  // 颈 / 肩的索引（用于头的朝向）—— 按**角色**找，不按名字硬编码。
  const neckIndex = headIndex >= 0 ? parentIndex[headIndex] ?? -1 : -1;
  const leftShoulderIndex = names.findIndex(
    (name) => roles[name] === 'arm' && name.startsWith('l_'),
  );
  const rightShoulderIndex = names.findIndex(
    (name) => roles[name] === 'arm' && name.startsWith('r_'),
  );

  // ⚠️ **入场状态的初值**（审计 AD2 · P2）：`start_index > 0` 的成员在第 0 帧**还没入场**
  //   → 初值不能是 `true`（否则第一次 `update()` 之前，舞台原点上就有一个幽灵成员）。
  let present = track.startIndex === 0 && track.frameCount > 0;
  let visible = true;
  // ⚠️ **上一帧的姿态快照**（审计 AE9 · P3）：`applyForm()` 必须能在**没有当前帧**的
  //   情况下给出与 `update()` **一致**的可见性 → 记住上一次采样（**同一帧**的坐标与置信度）。
  let lastSample: PoseSample | undefined;
  let lastFacing = 0;
  let lastRoot: Vec3 = { x: 0, y: 0, z: 0 };
  let lastPositions: readonly Vec3[] = [];
  /** 逐关节的「背向压暗」方向（单位向量）：骨段的延伸方向；根关节用身体前方。 */
  let lastAxes: readonly Vec3[] = [];

  // 根关节（`joint_parents` 为 null 的那个）—— 走位的锚点。
  const rootIndex = parentIndex.findIndex((index) => index < 0);
  const rootNode = rootIndex >= 0 ? jointNodes[rootIndex] : undefined;

  // 未入场 → 整个组先藏起来（与 `present` 的初值一致）。
  group.visible = present;

  /**
   * **`both` 形态的剪影几何是否走「onion-skin」（半透明）材质**（**当前状态**）。
   *
   * ⚠️ **只在状态变化时改材质**：改 `material.opacity` / `material.transparent` 要让 three
   *   **重编译着色器**（`needsUpdate`）→ 每帧都改 = 每帧重编译（**性能事故**）。
   */
  let onionSkinApplied = false;

  /**
   * 施加**形态 → 剪影几何的材质**。
   *
   * ⚠️ **口径出处**：`实施方案.md` §4.7「`both` 的唯一视觉口径」（第三十八轮 · 审计 **AK1 · P2**）：
   *   `both` = **剪影几何降不透明度** + **骨架细骨保持不透明**（onion-skin）。
   *
   * ⚠️ **为什么必须这样**（AK1 的根因，**不是**绘制顺序问题）：
   *   剪影粗骨 = **米制半径**的圆柱（`figureRadiusM` → 前视 ≈ 12 ~ 13 px 宽），
   *   线段骨架 = 由**绝对 px 线宽**反算的细骨（4 px）→ **两者同轴同心**
   *   → 细骨**恒被粗骨包住** → 画了也**看不见**（**不报错、不提示**）。
   *   → 口径：剪影**降不透明度**（细骨透出来）、细骨**不透明**。
   *
   * @param form 人偶形态
   */
  function applySilhouetteMaterial(form: FigureForm): void {
    const onion = form === 'both';
    if (onion === onionSkinApplied) return;
    onionSkinApplied = onion;
    for (const entry of entries) {
      // ⚠️ **只改剪影几何**；骨架细骨**始终不透明**（否则「细骨从体块里透出来」不成立）。
      if (entry.kind === 'skeleton_bone') continue;
      entry.material.transparent = onion;
      entry.material.opacity = onion ? BOTH_SILHOUETTE_OPACITY : 1;
      // ⚠️ **半透明几何不写深度** → 剪影体块**互相透视**（onion-skin 的代价，规格里写明了）。
      entry.material.depthWrite = !onion;
      // ⚠️ `opacity` / `transparent` 是**着色器 uniform / 渲染列表状态** → 必须让 three 重编译。
      entry.material.needsUpdate = true;
    }
  }

  /**
   * 把可见性写进几何体（**唯一写 `visible` 的地方** —— 审计 AE9 · P3）。
   *
   * @param presentation 呈现参数
   * @param omittedFlags 逐关节的「被少关节绘制省略」标记
   * @param headOmitted 头是否被省略
   */
  function applyVisibility(
    presentation: ResolvedPresentation,
    omittedFlags: readonly boolean[],
    headOmitted: boolean,
  ): void {
    const form = resolveFigureForm(presentation.figure);
    // ⚠️ **形态 → 材质**与可见性**同源**（一处判定 → 两处不可能分叉；审计 AK1）。
    applySilhouetteMaterial(presentation.figure);
    for (const bone of silhouetteBones) if (bone !== undefined) bone.visible = form.silhouette;
    for (const bone of skeletonBones) if (bone !== undefined) bone.visible = form.skeleton;
    for (const [index, ball] of jointBalls.entries()) {
      if (ball === undefined) continue;
      ball.visible = resolveFigureVisibility(form, {
        simplified: presentation.simplifiedFigure,
        omitted: omittedFlags[index] === true,
      }).jointBalls;
    }
    for (const [index, cap] of endCaps.entries()) {
      if (cap === undefined) continue;
      cap.visible = resolveFigureVisibility(form, {
        simplified: presentation.simplifiedFigure,
        omitted: omittedFlags[index] === true,
      }).endCaps;
    }
    if (head !== undefined) {
      head.visible = resolveFigureVisibility(form, {
        simplified: presentation.simplifiedFigure,
        omitted: headOmitted,
      }).head;
    }
  }

  /**
   * 算逐关节的「被省略」标记（**唯一实现** —— `update()` 与 `applyForm()` 都调它）。
   *
   * @param sample 姿态快照
   * @param presentation 呈现参数
   * @returns 逐关节标记 + 头标记
   */
  function omittedOf(
    sample: PoseSample,
    presentation: ResolvedPresentation,
  ): { readonly joints: readonly boolean[]; readonly head: boolean } {
    return resolveOmittedFlags(track, sample, presentation);
  }

  const figure: FigureAssembly = {
    memberId: track.memberId,
    group,
    jointNodes,
    jointNames: names,
    rootNode,
    silhouetteBones,
    skeletonBones,
    jointBalls,
    endCaps,
    head,
    get present(): boolean {
      return present;
    },
    get facing(): number {
      return lastFacing;
    },
    get root(): Vec3 {
      return lastRoot;
    },
    get jointPositions(): readonly Vec3[] {
      return lastPositions;
    },
    update(
      frame: number,
      presentation: ResolvedPresentation,
      options?: { readonly fraction?: number; readonly interpolation?: InterpolationMode },
    ): void {
      const fraction = options?.fraction ?? 0;
      const interpolation = options?.interpolation ?? 'none';
      const sample = samplePose(track, frame, fraction, interpolation);
      lastSample = sample;
      lastFacing = sample.facing;
      lastPositions = sample.positions;
      present = sample.present;
      group.visible = sample.present && visible;
      if (!sample.present) {
        lastRoot = { x: 0, y: 0, z: 0 };
        lastAxes = [];
        return;
      }
      const positions = sample.positions;
      const rootPosition = positions[0];
      lastRoot =
        rootPosition === undefined ? { x: 0, y: 0, z: 0 } : { x: rootPosition.x, y: 0, z: rootPosition.z };

      // ⚠️ **形态可见性的单一真相源**（审计 AD1 · P2）。
      const form = resolveFigureForm(presentation.figure);
      const radius = presentation.figureRadiusM;
      const direction = new THREE.Vector3();

      // 逐关节的「背向压暗」方向：骨段的延伸方向；根关节用**身体前方**（facing）。
      const axes: Vec3[] = [];
      for (let i = 0; i < names.length; i += 1) {
        const parent = parentIndex[i] ?? -1;
        const position = positions[i];
        const parentPosition = parent >= 0 ? positions[parent] : undefined;
        if (position === undefined) {
          axes.push({ x: 0, y: 0, z: 0 });
          continue;
        }
        if (parentPosition === undefined) {
          axes.push({ x: Math.sin(sample.facing), y: 0, z: Math.cos(sample.facing) });
          continue;
        }
        const dx = position.x - parentPosition.x;
        const dy = position.y - parentPosition.y;
        const dz = position.z - parentPosition.z;
        const length = Math.hypot(dx, dy, dz);
        axes.push(
          length > 1e-9
            ? { x: dx / length, y: dy / length, z: dz / length }
            : { x: Math.sin(sample.facing), y: 0, z: Math.cos(sample.facing) },
        );
      }
      lastAxes = axes;

      for (let i = 0; i < names.length; i += 1) {
        const node = jointNodes[i];
        const position = positions[i];
        if (node === undefined || position === undefined) continue;
        const parent = parentIndex[i] ?? -1;
        const parentPosition = parent >= 0 ? positions[parent] : undefined;
        // 节点的**局部**位移 = 子世界坐标 − 父世界坐标（层级来自包内 → 局部量随之改变）。
        const local: Vec3 =
          parentPosition === undefined
            ? { x: position.x, y: position.y, z: position.z }
            : {
                x: position.x - parentPosition.x,
                y: position.y - parentPosition.y,
                z: position.z - parentPosition.z,
              };
        node.position.set(local.x, local.y, local.z);

        // 骨骼：父 → 子（长度 = |局部位移|；粗细 = 档位给的肢体半径）。
        const length = Math.hypot(local.x, local.y, local.z);
        direction.set(local.x, local.y, local.z);
        if (length > 1e-9) direction.multiplyScalar(1 / length);
        const bone = silhouetteBones[i];
        const thin = skeletonBones[i];
        for (const mesh of [bone, thin]) {
          if (mesh === undefined) continue;
          mesh.position.set(local.x / 2, local.y / 2, local.z / 2);
          mesh.quaternion.setFromUnitVectors(UP, direction);
          const thickness = mesh === bone ? radius : radius * SKELETON_BONE_SCALE;
          mesh.scale.set(thickness, length, thickness);
        }

        // 置信度 → 低置信度关节的处理（少关节绘制 / 高亮）。
        const confidence = sample.confidences[i] ?? 1;
        const low = confidence < presentation.confidenceThreshold;
        const omitted = presentation.omitLowConfidenceJoints && low;
        const ball = jointBalls[i];
        if (ball !== undefined) {
          ball.scale.setScalar(radius * JOINT_BALL_SCALE);
          // ⚠️ **与形态合取**（审计 AD1 · P2）：`skeleton` 形态**不画关节球**
          //   （原实现无条件写回 `!omitted` → 每帧把关节球拉回来 → 形态切换只生效一半）。
          ball.visible = resolveFigureVisibility(form, {
            simplified: presentation.simplifiedFigure,
            omitted,
          }).jointBalls;
        }
        const cap = endCaps[i];
        if (cap !== undefined) {
          cap.scale.setScalar(radius * END_CAP_SCALE);
          // ⚠️ **与形态合取**（审计 AD1 · P2）：小圆头属于剪影几何。
          cap.visible = resolveFigureVisibility(form, {
            simplified: presentation.simplifiedFigure,
            omitted,
          }).endCaps;
        }
      }

      // 头的朝向：长轴 = 解剖学左右（l_shoulder − r_shoulder），上轴 = 颈 → 头。
      if (head !== undefined && headIndex >= 0) {
        const headPosition = positions[headIndex];
        const neckPosition = neckIndex >= 0 ? positions[neckIndex] : undefined;
        const leftShoulder = leftShoulderIndex >= 0 ? positions[leftShoulderIndex] : undefined;
        const rightShoulder = rightShoulderIndex >= 0 ? positions[rightShoulderIndex] : undefined;
        const up = new THREE.Vector3(0, 1, 0);
        if (headPosition !== undefined && neckPosition !== undefined) {
          const delta = new THREE.Vector3(
            headPosition.x - neckPosition.x,
            headPosition.y - neckPosition.y,
            headPosition.z - neckPosition.z,
          );
          if (delta.lengthSq() > 1e-12) up.copy(delta.normalize());
        }
        const left = new THREE.Vector3(1, 0, 0);
        if (leftShoulder !== undefined && rightShoulder !== undefined) {
          const delta = new THREE.Vector3(
            leftShoulder.x - rightShoulder.x,
            leftShoulder.y - rightShoulder.y,
            leftShoulder.z - rightShoulder.z,
          );
          if (delta.lengthSq() > 1e-12) left.copy(delta.normalize());
        }
        const forward = new THREE.Vector3().crossVectors(left, up);
        if (forward.lengthSq() > 1e-12) forward.normalize();
        const basis = new THREE.Matrix4().makeBasis(left, up, forward);
        head.quaternion.setFromRotationMatrix(basis);
        head.scale.set(HEAD_RADIUS.x, HEAD_RADIUS.y, HEAD_RADIUS.z);
      }

      // ⚠️ **可见性：与 `applyForm()` 同一份判定**（审计 AE9 · P3）→ 没有「中间态」。
      const omitted = omittedOf(sample, presentation);
      applyVisibility(presentation, omitted.joints, omitted.head);
      applyBaseColors(presentation, sample);
    },
    applyForm(presentation: ResolvedPresentation): void {
      // ⚠️ **与 `update()` 同一份判定**（审计 AE9 · P3）→ 没有「中间态」。
      //   `applyForm()` 用的是**上一帧的采样**（同一帧的坐标与置信度），
      //   而 `update()` 用的是**当前帧的采样** → 两者对**同一帧**必然一致。
      if (lastSample === undefined) {
        applyVisibility(presentation, [], false);
        return;
      }
      const omitted = omittedOf(lastSample, presentation);
      applyVisibility(presentation, omitted.joints, omitted.head);
      applyBaseColors(presentation, lastSample);
    },
    collectDrawItems(): readonly FigureDrawItem[] {
      if (!group.visible || lastSample === undefined || !lastSample.present) return [];
      const items: FigureDrawItem[] = [];
      for (const entry of entries) {
        if (!entry.mesh.visible) continue;
        const position = lastPositions[entry.jointIndex];
        if (position === undefined) continue;
        const parentPosition =
          entry.parentJointIndex >= 0 ? lastPositions[entry.parentJointIndex] : undefined;
        const parentName =
          entry.parentJointIndex >= 0 ? (names[entry.parentJointIndex] ?? null) : null;
        const axis = lastAxes[entry.jointIndex] ?? { x: 0, y: 0, z: 0 };
        // ⚠️ **骨架骨（线段）的半径由渲染计划按 px 反算** → 这里给 0；
        //   **剪影粗骨**是「身体」→ 半径是**米制**的（肢体半径），不是线宽。
        const isSkeletonBone = entry.kind === 'skeleton_bone';
        const isBoneKind = entry.kind === 'silhouette_bone' || entry.kind === 'skeleton_bone';
        const scale = entry.mesh.scale;
        const radiusM = isSkeletonBone ? 0 : Math.abs(scale.x);
        const isHead = entry.kind === 'head';
        items.push({
          id: entry.id,
          kind: entry.kind,
          jointName: names[entry.jointIndex] ?? '',
          parentJointName: parentName,
          side: entry.side,
          // ⚠️ **骨段的起点 = 父关节**（剪影粗骨与骨架细骨都是「父 → 子」）。
          from: isBoneKind && parentPosition !== undefined ? parentPosition : position,
          to: position,
          axis,
          // ⚠️ three 的 `getHexString()` **不带 `#`** → three 的 `Color.set()` 认不出来 → 必须补上。
          baseColor: `#${entry.baseColor.getHexString()}`,
          radiusM,
          radiusXm: isHead ? Math.abs(scale.x) : radiusM,
          radiusYm: isHead ? Math.abs(scale.y) : radiusM,
          lowConfidence: entry.lowConfidence,
        });
      }
      return items;
    },
    getMesh(id: string): THREE.Mesh | undefined {
      for (const entry of entries) {
        if (entry.id === id) return entry.mesh;
      }
      return undefined;
    },
    setVisible(next: boolean): void {
      visible = next;
      group.visible = next && present;
    },
    dispose(): void {
      boneGeometry.dispose();
      thinBoneGeometry.dispose();
      ballGeometry.dispose();
      capGeometry.dispose();
      headGeometry.dispose();
      for (const entry of entries) entry.material.dispose();
    },
  };

  /**
   * 把**基色**写进每个几何体（低置信度高亮也在这一步）。
   *
   * ⚠️ **深度线索的明度 / 背向压暗由渲染计划叠加**（`render-plan.ts`）→ 这里只写**基色**。
   *
   * @param presentation 呈现参数
   * @param sample 姿态快照
   */
  function applyBaseColors(presentation: ResolvedPresentation, sample: PoseSample): void {
    for (const entry of entries) {
      const confidence = sample.confidences[entry.jointIndex] ?? 1;
      const low = confidence < presentation.confidenceThreshold;
      const color =
        presentation.confidenceHighlight && low ? materials.highlight : baseColorOf(entry.side);
      entry.baseColor.copy(color);
      entry.material.color.copy(color);
      entry.lowConfidence = low;
    }
  }

  return figure;
}
