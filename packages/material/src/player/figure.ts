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
 */
import * as THREE from 'three';

import type { FullTrackView, Vec3 } from '@material/material/core/model';

import type { ResolvedPresentation } from './presentation.js';

/** 人偶用的材质（**由场景创建并共享**；颜色来自 `resolvePresentation`）。 */
export interface FigureMaterials {
  /** 解剖学**左**（红系）。 */
  readonly left: THREE.Material;
  /** 解剖学**右**（蓝系）。 */
  readonly right: THREE.Material;
  /** 中性部件（躯干 / 头）。 */
  readonly center: THREE.Material;
  /** 低置信度高亮。 */
  readonly highlight: THREE.Material;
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
  /**
   * 更新到某一帧的位姿（**由 `t` 推导**，无累加）。
   *
   * @param frame 全局帧号
   * @param presentation 当前呈现参数（决定简化 / 少关节绘制 / 置信度高亮）
   */
  update(frame: number, presentation: ResolvedPresentation): void;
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

/** 向上方向（把圆柱摆到骨头上用）。 */
const UP = new THREE.Vector3(0, 1, 0);

/**
 * 造一个人偶（一个 full 轨成员）。
 *
 * @param track 该成员的 full 轨
 * @param materials 共享材质（颜色来自 `resolvePresentation`）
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
    const bone = new THREE.Mesh(boneGeometry, materialOf(side, materials));
    bone.name = `silhouette-bone:${name}`;
    const thin = new THREE.Mesh(thinBoneGeometry, materialOf(side, materials));
    thin.name = `skeleton-bone:${name}`;
    jointNodes[parent]?.add(bone);
    jointNodes[parent]?.add(thin);
    silhouetteBones.push(bone);
    skeletonBones.push(thin);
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
    const ball = new THREE.Mesh(ballGeometry, materialOf(side, materials));
    ball.name = `joint-ball:${name ?? ''}`;
    jointNodes[i]?.add(ball);
    jointBalls.push(ball);
    if (role === 'hand' || role === 'foot') {
      const cap = new THREE.Mesh(capGeometry, materialOf(side, materials));
      cap.name = `end-cap:${name ?? ''}`;
      jointNodes[i]?.add(cap);
      endCaps.push(cap);
    } else {
      endCaps.push(undefined);
    }
  }

  // 头：**椭圆**（左-右宽 / 前后窄）且**随头旋转**（朝向线索 —— 纯骨架没有脸）。
  const headIndex = names.findIndex((name) => roles[name] === 'head');
  const headGeometry = new THREE.SphereGeometry(1, 16, 12);
  let head: THREE.Object3D | undefined;
  if (headIndex >= 0) {
    const mesh = new THREE.Mesh(headGeometry, materials.center);
    // ⚠️ 椭球的形状**在创建时就定好**（不等到第一帧 update）——「头是椭圆」是**装配属性**。
    mesh.scale.set(HEAD_RADIUS.x, HEAD_RADIUS.y, HEAD_RADIUS.z);
    mesh.name = `head:${names[headIndex] ?? ''}`;
    jointNodes[headIndex]?.add(mesh);
    head = mesh;
  }

  // 颈 / 肩的索引（用于头的朝向）—— 按**角色**找，不按名字硬编码。
  const neckIndex = headIndex >= 0 ? parentIndex[headIndex] ?? -1 : -1;
  const leftShoulderIndex = names.findIndex(
    (name) => roles[name] === 'arm' && name.startsWith('l_'),
  );
  const rightShoulderIndex = names.findIndex(
    (name) => roles[name] === 'arm' && name.startsWith('r_'),
  );

  let present = true;
  let visible = true;

  // 根关节（`joint_parents` 为 null 的那个）—— 走位的锚点。
  const rootIndex = parentIndex.findIndex((index) => index < 0);
  const rootNode = rootIndex >= 0 ? jointNodes[rootIndex] : undefined;

  /** 该成员在某一帧的关节世界坐标。 */
  function worldPositions(frame: number): Vec3[] {
    const result: Vec3[] = [];
    for (let i = 0; i < names.length; i += 1) result.push(track.getPosition(frame, i));
    return result;
  }

  const figure: FigureAssembly = {
    memberId: track.memberId,
    group,
    jointNodes,
    rootNode,
    silhouetteBones,
    skeletonBones,
    jointBalls,
    endCaps,
    head,
    get present(): boolean {
      return present;
    },
    update(frame: number, presentation: ResolvedPresentation): void {
      // 轨长覆盖不到这一帧 → 该成员**还没入场**
      // （v1 不支持中途退场：轨道必须延伸到 `choreo.frame_count`）。
      const inTrack = frame >= track.startIndex && frame < track.startIndex + track.frameCount;
      present = inTrack;
      group.visible = inTrack && visible;
      if (!inTrack) return;

      const radius = presentation.figureRadiusM;
      const world = worldPositions(frame);
      const direction = new THREE.Vector3();

      for (let i = 0; i < names.length; i += 1) {
        const node = jointNodes[i];
        const position = world[i];
        if (node === undefined || position === undefined) continue;
        const parent = parentIndex[i] ?? -1;
        const parentPosition = parent >= 0 ? world[parent] : undefined;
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
        const confidence = track.getConfidence(frame, i);
        const low = confidence < presentation.confidenceThreshold;
        const omitted = presentation.omitLowConfidenceJoints && low;
        const ball = jointBalls[i];
        if (ball !== undefined) {
          ball.scale.setScalar(radius * JOINT_BALL_SCALE);
          ball.visible = !omitted;
          ball.material =
            presentation.confidenceHighlight && low
              ? materials.highlight
              : materialOf(sideOf(names[i] ?? ''), materials);
        }
        const cap = endCaps[i];
        if (cap !== undefined) {
          cap.scale.setScalar(radius * END_CAP_SCALE);
          cap.visible = !presentation.simplifiedFigure && !omitted;
        }
      }

      // 头的朝向：长轴 = 解剖学左右（l_shoulder − r_shoulder），上轴 = 颈 → 头。
      if (head !== undefined && headIndex >= 0) {
        const headPosition = world[headIndex];
        const neckPosition = neckIndex >= 0 ? world[neckIndex] : undefined;
        const leftShoulder = leftShoulderIndex >= 0 ? world[leftShoulderIndex] : undefined;
        const rightShoulder = rightShoulderIndex >= 0 ? world[rightShoulderIndex] : undefined;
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
        const headConfidence = track.getConfidence(frame, headIndex);
        head.visible =
          !(presentation.omitLowConfidenceJoints && headConfidence < presentation.confidenceThreshold);
      }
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
    },
  };

  return figure;
}

/**
 * 关节的**左右侧**。
 *
 * ⚠️ **左右由关节名的 `l_` / `r_` 前缀判定**（`AGENTS.md` §6 的命名约定）——
 *   包内的 `joint_roles` 只区分**角色**（头 / 躯干 / 臂 / 手 / 腿 / 脚），**不分左右**。
 *   → 颜色**始终**标记解剖学左右：镜像只是画面左右对调，**颜色不换边**。
 *
 * @param name 关节名
 * @returns `'left'` / `'right'` / `'center'`
 */
function sideOf(name: string): 'left' | 'right' | 'center' {
  if (name.startsWith('l_')) return 'left';
  if (name.startsWith('r_')) return 'right';
  return 'center';
}

/**
 * 取某一侧对应的材质。
 *
 * @param side 侧
 * @param materials 材质表
 * @returns 材质
 */
function materialOf(side: 'left' | 'right' | 'center', materials: FigureMaterials): THREE.Material {
  if (side === 'left') return materials.left;
  if (side === 'right') return materials.right;
  return materials.center;
}
