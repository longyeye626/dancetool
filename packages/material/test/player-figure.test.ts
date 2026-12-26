/**
 * **人偶剪影 / 场景装配单测**（T08）。
 *
 * ⚠️ **判据分型**（审计 S2）：本文件全部是**许可型 / 公式型**断言。
 *
 * ⚠️ **测试数据是现造的**（不新增 fixture 文件 —— 审计 R3）：
 *   一个「绕 Y 轴逐帧转身」的假人偶 + 一条**低置信度**关节 → 用来验
 *   「头随头旋转」「少关节绘制」「姿态由 `t` 推导」。
 */
import * as THREE from 'three';
import { describe, expect, it } from 'vitest';

import { THEME_COLORS } from '@material/material/core/model';
import type { Material as MaterialPackage } from '@material/material/core/model';
import { resolveCameraPose } from '../src/player/camera';
import { resolvePresentation } from '../src/player/presentation';
import { createSceneAssembly, type SceneAssembly } from '../src/player/scene';
import { createViewState, type ViewState } from '../src/player/view-state';
import { POSE, makeLateEntryMaterial, makePlayerMaterial } from './helpers/player-package';

/**
 * 取一个关节节点的**世界坐标**（沿父链累加）。
 *
 * @param node 关节节点
 * @returns 世界坐标
 */
function worldPositionOf(node: THREE.Object3D): THREE.Vector3 {
  const result = new THREE.Vector3();
  let current: THREE.Object3D | null = node;
  while (current !== null) {
    result.add(current.position);
    current = current.parent;
  }
  return result;
}

/**
 * 装配一个场景。
 *
 * @param material 素材包
 * @param view ViewState
 * @param tier 档位
 * @returns 场景装配
 */
function assemble(
  material: MaterialPackage,
  view: ViewState,
  tier: 'low' | 'mid' | 'high',
): SceneAssembly {
  return createSceneAssembly(material, resolvePresentation(view, tier));
}

describe('场景装配 · 人偶与层级', () => {
  it('**只有 full 轨成员**有人偶（root 轨只存走位与朝向）', () => {
    const assembly = assemble(makePlayerMaterial(), createViewState(), 'mid');
    expect(assembly.figures).toHaveLength(1);
    expect(assembly.figures[0]?.memberId).toBe('center');
  });

  it('关节层级**来自包内 `joint_parents`**（不是渲染器写死的）', () => {
    const assembly = assemble(makePlayerMaterial(), createViewState(), 'mid');
    const nodes = assembly.figures[0]?.jointNodes ?? [];
    // l_wrist（7）的父是 l_elbow（6）。
    expect(nodes[7]?.parent).toBe(nodes[6]);
  });

  it('**改包里的父关节 → 装配跟着变**（反例：渲染器若写死层级，这条会红）', () => {
    const assembly = assemble(
      makePlayerMaterial((pkg) => {
        const tracks = pkg['choreo'] as { tracks: Record<string, unknown>[] };
        const skeleton = tracks.tracks[0]?.['skeleton'] as { joint_parents: Record<string, unknown> };
        skeleton.joint_parents['l_wrist'] = 'chest';
      }),
      createViewState(),
      'mid',
    );
    const nodes = assembly.figures[0]?.jointNodes ?? [];
    expect(nodes[7]?.parent).toBe(nodes[2]); // chest
    expect(nodes[7]?.parent).not.toBe(nodes[6]); // 不再是 l_elbow
  });

  it('关节的**世界坐标**就是轨道里的坐标（姿态直接赋值，不累加）', () => {
    const assembly = assemble(makePlayerMaterial(), createViewState(), 'mid');
    const presentation = resolvePresentation(createViewState(), 'mid');
    assembly.update(10, presentation);
    const wrist = assembly.figures[0]?.jointNodes[7];
    expect(wrist).toBeDefined();
    const expected = new THREE.Vector3(
      POSE['l_wrist']?.[0] ?? 0,
      POSE['l_wrist']?.[1] ?? 0,
      POSE['l_wrist']?.[2] ?? 0,
    );
    expected.applyAxisAngle(new THREE.Vector3(0, 1, 0), 10 * 0.05);
    const actual = worldPositionOf(wrist as THREE.Object3D);
    expect(actual.x).toBeCloseTo(expected.x, 6);
    expect(actual.y).toBeCloseTo(expected.y, 6);
    expect(actual.z).toBeCloseTo(expected.z, 6);
  });

  it('同一个帧更新两次 → **逐位相同**（纯函数，无累加）', () => {
    const material = makePlayerMaterial();
    const view = createViewState();
    const presentation = resolvePresentation(view, 'mid');
    const assembly = assemble(material, view, 'mid');
    assembly.update(7, presentation);
    const before = (assembly.figures[0]?.jointNodes ?? []).map((node) => node.position.clone());
    assembly.update(20, presentation);
    assembly.update(7, presentation);
    const after = (assembly.figures[0]?.jointNodes ?? []).map((node) => node.position.clone());
    expect(after.length).toBe(before.length);
    after.forEach((position, index) => {
      expect(position.x).toBe(before[index]?.x);
      expect(position.y).toBe(before[index]?.y);
      expect(position.z).toBe(before[index]?.z);
    });
  });
});

describe('场景装配 · 头（椭圆 + 随头旋转）', () => {
  it('头是**椭圆**（左-右宽 / 前后窄），不是球', () => {
    const assembly = assemble(makePlayerMaterial(), createViewState(), 'mid');
    const head = assembly.figures[0]?.head;
    expect(head).toBeDefined();
    const scale = (head as THREE.Object3D).scale;
    expect(scale.x).toBeGreaterThan(scale.z);
  });

  it('头的长轴 = 解剖学左右（l_shoulder − r_shoulder）', () => {
    const assembly = assemble(makePlayerMaterial(), createViewState(), 'mid');
    const presentation = resolvePresentation(createViewState(), 'mid');
    assembly.update(5, presentation);
    const figure = assembly.figures[0];
    const nodes = figure?.jointNodes ?? [];
    const left = worldPositionOf(nodes[5] as THREE.Object3D); // l_shoulder
    const right = worldPositionOf(nodes[8] as THREE.Object3D); // r_shoulder
    const expected = left.clone().sub(right).normalize();
    const axis = new THREE.Vector3(1, 0, 0).applyQuaternion((figure?.head as THREE.Object3D).quaternion);
    expect(axis.x).toBeCloseTo(expected.x, 6);
    expect(axis.y).toBeCloseTo(expected.y, 6);
    expect(axis.z).toBeCloseTo(expected.z, 6);
  });

  it('**头随头旋转**：身体朝向变了，头的朝向也跟着变', () => {
    const assembly = assemble(makePlayerMaterial(), createViewState(), 'mid');
    const presentation = resolvePresentation(createViewState(), 'mid');
    assembly.update(0, presentation);
    const quaternionAt0 = (assembly.figures[0]?.head as THREE.Object3D).quaternion.clone();
    assembly.update(12, presentation);
    const quaternionAt12 = (assembly.figures[0]?.head as THREE.Object3D).quaternion.clone();
    expect(quaternionAt12.angleTo(quaternionAt0)).toBeGreaterThan(0.1);
  });
});

/**
 * **人偶形态的可见性集合**（用来逐项断言「形态切换真的换几何」）。
 *
 * ⚠️ **undefined（根关节没有骨 / 非手脚没有小圆头）不算命中** —— 只看**存在**的那些。
 *
 * @param assembly 场景装配
 * @returns 可见性集合
 */
function formVisibility(assembly: SceneAssembly): {
  readonly silhouetteBones: boolean[];
  readonly skeletonBones: boolean[];
  readonly jointBalls: boolean[];
  readonly endCaps: boolean[];
  readonly head: boolean;
} {
  const figure = assembly.figures[0];
  const pick = (items: readonly (THREE.Mesh | undefined)[]): boolean[] =>
    items.filter((item): item is THREE.Mesh => item !== undefined).map((item) => item.visible);
  return {
    silhouetteBones: pick(figure?.silhouetteBones ?? []),
    skeletonBones: pick(figure?.skeletonBones ?? []),
    jointBalls: pick(figure?.jointBalls ?? []),
    endCaps: pick(figure?.endCaps ?? []),
    head: figure?.head?.visible ?? false,
  };
}

describe('场景装配 · 人偶形态切换（审计 AD1 · P2）', () => {
  it('**`skeleton`：关节球 / 小圆头 / 头一个都不画**（形态切换只生效一半的反例）', () => {
    const material = makePlayerMaterial();
    const view = createViewState({ figure: 'skeleton' });
    const assembly = assemble(material, view, 'high');
    assembly.update(0, resolvePresentation(view, 'high'));
    const visible = formVisibility(assembly);
    // 细骨架**画**（这是 `skeleton` 形态的全部内容）。
    expect(visible.skeletonBones.length).toBeGreaterThan(0);
    expect(visible.skeletonBones.every((on) => on)).toBe(true);
    // ⚠️ **非空断言**（避免「空数组的 every 恒真」这种假绿）。
    expect(visible.jointBalls.length).toBeGreaterThan(0);
    expect(visible.endCaps.length).toBeGreaterThan(0);
    expect(visible.silhouetteBones.length).toBeGreaterThan(0);
    // 剪影几何**一个都不画**。
    expect(visible.silhouetteBones.every((on) => !on)).toBe(true);
    expect(visible.jointBalls.every((on) => !on)).toBe(true);
    expect(visible.endCaps.every((on) => !on)).toBe(true);
    expect(visible.head).toBe(false);
  });

  it('**`silhouette`：剪影几何全画、细骨不画**', () => {
    const material = makePlayerMaterial();
    const view = createViewState({ figure: 'silhouette' });
    const assembly = assemble(material, view, 'high');
    assembly.update(0, resolvePresentation(view, 'high'));
    const visible = formVisibility(assembly);
    expect(visible.jointBalls.length).toBeGreaterThan(0);
    expect(visible.endCaps.length).toBeGreaterThan(0);
    expect(visible.silhouetteBones.every((on) => on)).toBe(true);
    expect(visible.skeletonBones.every((on) => !on)).toBe(true);
    expect(visible.jointBalls.every((on) => on)).toBe(true);
    expect(visible.endCaps.every((on) => on)).toBe(true);
    expect(visible.head).toBe(true);
  });

  it('**`both`：两套几何都画**', () => {
    const material = makePlayerMaterial();
    const view = createViewState({ figure: 'both' });
    const assembly = assemble(material, view, 'high');
    assembly.update(0, resolvePresentation(view, 'high'));
    const visible = formVisibility(assembly);
    expect(visible.silhouetteBones.every((on) => on)).toBe(true);
    expect(visible.skeletonBones.every((on) => on)).toBe(true);
    expect(visible.jointBalls.every((on) => on)).toBe(true);
    expect(visible.endCaps.every((on) => on)).toBe(true);
    expect(visible.head).toBe(true);
  });

  it('**形态切换在每一帧都成立**（不是只在装配时成立一次）', () => {
    const material = makePlayerMaterial();
    const view = createViewState({ figure: 'skeleton' });
    const assembly = assemble(material, view, 'high');
    const presentation = resolvePresentation(view, 'high');
    // 先在 `silhouette` 下跑一帧（把关节球 / 头**拉起来**），再切到 `skeleton`。
    const silhouetteView = createViewState({ figure: 'silhouette' });
    assembly.applyPresentation(resolvePresentation(silhouetteView, 'high'));
    assembly.update(0, resolvePresentation(silhouetteView, 'high'));
    expect(formVisibility(assembly).jointBalls.every((on) => on)).toBe(true);
    // 切形态 → 再跑一帧 → 关节球 / 小圆头 / 头**必须**被收回去。
    assembly.applyPresentation(presentation);
    assembly.update(1, presentation);
    const visible = formVisibility(assembly);
    expect(visible.jointBalls.every((on) => !on)).toBe(true);
    expect(visible.endCaps.every((on) => !on)).toBe(true);
    expect(visible.head).toBe(false);
  });
});

describe('可见性判定的**单一真相源**（审计 AE9 · P3）', () => {
  it('**applyForm() 与 update() 给出完全一致的可见性**（不再有中间态）', () => {
    const material = makePlayerMaterial();
    const view = createViewState();
    // 低档 = 简化人偶 + 少关节绘制（两条降级开关**同时**打开 → 最容易分叉的组合）。
    const presentation = resolvePresentation(view, 'low');
    const assembly = assemble(material, view, 'low');
    assembly.update(0, presentation);
    const afterUpdate = formVisibility(assembly);

    // 换呈现参数 → 走 applyForm()（旧实现在这里**只**看形态 → 与 update() 分叉）。
    assembly.applyPresentation(presentation);
    const afterApplyForm = formVisibility(assembly);

    expect(afterApplyForm).toEqual(afterUpdate);
  });

  it('低置信度关节在 applyForm() 之后**仍然不画**（旧实现会把它画回来）', () => {
    const material = makePlayerMaterial();
    const view = createViewState();
    const presentation = resolvePresentation(view, 'low');
    const assembly = assemble(material, view, 'low');
    assembly.update(0, presentation);
    // l_wrist（7 号）的置信度是 0.1 → 低档被「少关节绘制」省略。
    expect(assembly.figures[0]?.jointBalls[7]?.visible).toBe(false);

    assembly.applyPresentation(presentation);
    expect(assembly.figures[0]?.jointBalls[7]?.visible).toBe(false);
  });

  it('「简化人偶」在 applyForm() 之后**仍然不画小圆头**（旧实现会把它画回来）', () => {
    const material = makePlayerMaterial();
    const view = createViewState();
    const presentation = resolvePresentation(view, 'low');
    const assembly = assemble(material, view, 'low');
    assembly.update(0, presentation);
    expect(assembly.figures[0]?.endCaps[14]?.visible).toBe(false);

    assembly.applyPresentation(presentation);
    expect(assembly.figures[0]?.endCaps[14]?.visible).toBe(false);
  });
});

describe('场景装配 · 成员入场可见性（审计 AD2 · P2）', () => {
  it('**未入场的成员不画任何东西**（本体与地面投影都不可见）', () => {
    const material = makeLateEntryMaterial(5);
    const view = createViewState();
    const presentation = resolvePresentation(view, 'mid'); // mid 档：地面投影**开**
    const assembly = assemble(material, view, 'mid');
    const disc = assembly.scene.getObjectByName('ground-shadow:center');
    expect(disc).toBeDefined();
    // 第 0 ~ 4 帧：成员**还没出场** → 本体与投影**都不可见**。
    for (const frame of [0, 1, 4]) {
      assembly.update(frame, presentation);
      expect(assembly.figures[0]?.present).toBe(false);
      expect(assembly.figures[0]?.group.visible).toBe(false);
      expect(disc?.visible).toBe(false);
    }
    // 第 5 帧起：出场 → 本体与投影**都可见**。
    assembly.update(5, presentation);
    expect(assembly.figures[0]?.present).toBe(true);
    expect(assembly.figures[0]?.group.visible).toBe(true);
    expect(disc?.visible).toBe(true);
  });
});

describe('场景装配 · 颜色与降级', () => {
  it('左右配色来自呈现参数（**左红右蓝**，解剖学左右）', () => {
    const view = createViewState();
    const assembly = assemble(makePlayerMaterial(), view, 'mid');
    const presentation = resolvePresentation(view, 'mid');
    assembly.update(0, presentation);
    const figure = assembly.figures[0];
    const leftBone = figure?.silhouetteBones[6]; // l_elbow
    const rightBone = figure?.silhouetteBones[9]; // r_elbow
    const leftColor = (leftBone?.material as THREE.MeshLambertMaterial).color.getHexString();
    const rightColor = (rightBone?.material as THREE.MeshLambertMaterial).color.getHexString();
    expect(`#${leftColor}`).toBe(THEME_COLORS.dark.left);
    expect(`#${rightColor}`).toBe(THEME_COLORS.dark.right);
  });

  it('**镜像不换边**：颜色始终标记解剖学左右', () => {
    const view = createViewState({ mirror: true });
    const assembly = assemble(makePlayerMaterial(), view, 'mid');
    const presentation = resolvePresentation(view, 'mid');
    assembly.update(0, presentation);
    const leftBone = assembly.figures[0]?.silhouetteBones[6];
    const color = (leftBone?.material as THREE.MeshLambertMaterial).color.getHexString();
    expect(`#${color}`).toBe(THEME_COLORS.dark.left);
    expect(presentation.mirror).toBe(true);
  });

  it('**少关节绘制**：低档省略低置信度关节，高档照画', () => {
    const material = makePlayerMaterial();
    const view = createViewState();
    const low = assemble(material, view, 'low');
    low.update(0, resolvePresentation(view, 'low'));
    expect(low.figures[0]?.jointBalls[7]?.visible).toBe(false); // l_wrist（置信度 0.1）
    const high = assemble(material, view, 'high');
    high.update(0, resolvePresentation(view, 'high'));
    expect(high.figures[0]?.jointBalls[7]?.visible).toBe(true);
  });

  it('**简化人偶**：低档省略手/脚小圆头，中档照画', () => {
    const material = makePlayerMaterial();
    const view = createViewState();
    // ⚠️ 用 **l_toe（14，置信度 1.0）** —— l_wrist 的置信度是 0.1，
    //   中档也会因「少关节绘制」被省略 → 测的就不是「简化」这一项了。
    const low = assemble(material, view, 'low');
    low.update(0, resolvePresentation(view, 'low'));
    expect(low.figures[0]?.endCaps[14]?.visible).toBe(false);
    const mid = assemble(material, view, 'mid');
    mid.update(0, resolvePresentation(view, 'mid'));
    expect(mid.figures[0]?.endCaps[14]?.visible).toBe(true);
  });

  it('地面投影**跟着走位**（贴在成员脚下）', () => {
    const assembly = assemble(makePlayerMaterial(), createViewState(), 'mid');
    const presentation = resolvePresentation(createViewState(), 'mid');
    assembly.update(3, presentation);
    const disc = assembly.scene.getObjectByName('ground-shadow:center');
    expect(disc).toBeDefined();
    const root = assembly.figures[0]?.rootNode;
    expect(disc?.position.x).toBeCloseTo(root?.position.x ?? 0, 6);
    expect(disc?.position.z).toBeCloseTo(root?.position.z ?? 0, 6);
  });
});

/**
 * 收集运行期场景里的**所有网格**（含地面投影圆盘）。
 *
 * @param assembly 场景装配
 * @returns 网格列表
 */
function meshesOf(assembly: SceneAssembly): readonly THREE.Mesh[] {
  const meshes: THREE.Mesh[] = [];
  assembly.scene.traverse((object) => {
    if (object instanceof THREE.Mesh) meshes.push(object);
  });
  return meshes;
}

describe('场景装配 · 材质侧向（审计 AH1 · P2）', () => {
  it('**运行期场景里不得存在 `FrontSide` 网格**（镜像 = 翻转投影矩阵 → 缠绕反向 → 单面材质被剔掉，且不报错）', () => {
    const assembly = assemble(makePlayerMaterial(), createViewState(), 'mid');
    const meshes = meshesOf(assembly);
    // ⚠️ **非空断言**（否则「空集合的 every 恒真」= 假绿）。
    expect(meshes.length).toBeGreaterThan(0);
    // ⚠️ **地面投影圆盘必须在这份统计里**（否则这条断言根本管不到 AH1 的落点）。
    const disc = meshes.find((mesh) => mesh.name.startsWith('ground-shadow:'));
    expect(disc).toBeDefined();
    const offenders: string[] = [];
    for (const mesh of meshes) {
      const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
      for (const material of materials) {
        if (material.side !== THREE.DoubleSide) {
          offenders.push(`${mesh.name}:${material.type}`);
        }
      }
    }
    // ⚠️ **反例**：把 `scene.ts` 的 `shadowMaterial` 改回默认（`FrontSide`）→ 这里**必红**。
    expect(offenders).toEqual([]);
  });

  it('地面投影圆盘：**双面材质** + 镜像视图里**仍然在场**（不是被剔掉的那第 61 个网格）', () => {
    const view = createViewState({ mirror: true });
    const presentation = resolvePresentation(view, 'mid');
    const assembly = assemble(makePlayerMaterial(), view, 'mid');
    assembly.update(0, presentation);
    const disc = assembly.scene.getObjectByName('ground-shadow:center');
    expect(disc).toBeDefined();
    const mesh = disc as THREE.Mesh;
    // ⚠️ 材质是**双面** → 镜像后缠绕反向**不会**把它剔掉（AH1 的修复点）。
    const discMaterial = Array.isArray(mesh.material) ? mesh.material[0] : mesh.material;
    expect(discMaterial?.side).toBe(THREE.DoubleSide);
    // 圆盘**确实在场景里、且可见**（剔除发生在渲染阶段 → 可见性这一层不受影响）。
    expect(mesh.visible).toBe(true);
  });

  it('**镜像 = 翻转投影矩阵的 x** → 投影矩阵行列式的**符号翻转**（单面材质被剔掉的机制证据）', () => {
    const material = makePlayerMaterial();
    const assembly = assemble(material, createViewState(), 'mid');
    const pose = resolveCameraPose('front', material, 0);
    assembly.setCameraPose(pose, false);
    const normal = assembly.camera.projectionMatrix.determinant();
    assembly.setCameraPose(pose, true);
    const mirrored = assembly.camera.projectionMatrix.determinant();
    expect(normal).not.toBe(0);
    expect(mirrored).not.toBe(0);
    // ⚠️ **符号翻转 = 缠绕反向** → 这正是「材质必须 `DoubleSide`」的由来。
    expect(Math.sign(mirrored)).toBe(-Math.sign(normal));
  });
});

describe('场景装配 · `both` 形态的**可见性**（第三十八轮 · 审计 **AK1 · P2**）', () => {
  /**
   * 取某个形态下**剪影几何**与**骨架几何**的材质参数。
   *
   * ⚠️ **断言的对象是「材质」而不是「像素」** —— 像素层面由门禁 ① 的
   *   **「形态互异性」断言**守（`tool-web/scripts/visual/compare.ts`）。
   *
   * @param form 人偶形态
   * @returns 材质参数
   */
  function materialState(form: 'silhouette' | 'skeleton' | 'both'): {
    readonly silhouetteTransparent: boolean[];
    readonly silhouetteOpacity: number[];
    readonly silhouetteDepthWrite: boolean[];
    readonly skeletonTransparent: boolean[];
    readonly skeletonOpacity: number[];
    readonly skeletonDepthWrite: boolean[];
  } {
    const view = createViewState({ figure: form });
    const assembly = assemble(makePlayerMaterial(), view, 'high');
    assembly.update(0, resolvePresentation(view, 'high'));
    const figure = assembly.figures[0];
    const silhouetteMeshes = [
      ...(figure?.silhouetteBones ?? []),
      ...(figure?.jointBalls ?? []),
      ...(figure?.endCaps ?? []),
      ...(figure?.head === undefined ? [] : [figure.head]),
    ].filter((mesh): mesh is THREE.Mesh => mesh !== undefined);
    const skeletonMeshes = (figure?.skeletonBones ?? []).filter(
      (mesh): mesh is THREE.Mesh => mesh !== undefined,
    );
    const read = (meshes: readonly THREE.Mesh[]) =>
      meshes.map((mesh) => mesh.material as THREE.MeshLambertMaterial);
    return {
      silhouetteTransparent: read(silhouetteMeshes).map((material) => material.transparent),
      silhouetteOpacity: read(silhouetteMeshes).map((material) => material.opacity),
      silhouetteDepthWrite: read(silhouetteMeshes).map((material) => material.depthWrite),
      skeletonTransparent: read(skeletonMeshes).map((material) => material.transparent),
      skeletonOpacity: read(skeletonMeshes).map((material) => material.opacity),
      skeletonDepthWrite: read(skeletonMeshes).map((material) => material.depthWrite),
    };
  }

  it('**`both`：剪影几何半透明 + 不写深度，细骨保持不透明**（onion-skin 对照）', () => {
    const state = materialState('both');
    // ⚠️ **非空断言**（避免「空数组的 every 恒真」这种假绿）。
    expect(state.silhouetteOpacity.length).toBeGreaterThan(0);
    expect(state.skeletonOpacity.length).toBeGreaterThan(0);
    // 剪影几何：半透明、**不写深度**（体块互相透视 → 细骨透得出来）。
    expect(state.silhouetteTransparent.every((on) => on)).toBe(true);
    expect(state.silhouetteDepthWrite.every((on) => !on)).toBe(true);
    expect(state.silhouetteOpacity.every((opacity) => opacity > 0 && opacity < 1)).toBe(true);
    // 细骨：**始终不透明**、写深度 → 它才是「看得见的那一层」。
    expect(state.skeletonTransparent.every((on) => !on)).toBe(true);
    expect(state.skeletonOpacity.every((opacity) => opacity === 1)).toBe(true);
    expect(state.skeletonDepthWrite.every((on) => on)).toBe(true);
  });

  it('**`silhouette` / `skeleton` 两档的剪影几何不透明**（改动**只**落在 `both`）', () => {
    for (const form of ['silhouette', 'skeleton'] as const) {
      const state = materialState(form);
      expect(state.silhouetteOpacity.length).toBeGreaterThan(0);
      expect(state.silhouetteTransparent.every((on) => !on)).toBe(true);
      expect(state.silhouetteOpacity.every((opacity) => opacity === 1)).toBe(true);
      expect(state.silhouetteDepthWrite.every((on) => on)).toBe(true);
      // 细骨在两档里**同样不透明**（`skeleton` 档它就是主角）。
      expect(state.skeletonTransparent.every((on) => !on)).toBe(true);
      expect(state.skeletonOpacity.every((opacity) => opacity === 1)).toBe(true);
    }
  });

  it('**形态切换后材质跟着切**（`both` → `silhouette` 必须恢复不透明）', () => {
    const view = createViewState({ figure: 'both' });
    const assembly = assemble(makePlayerMaterial(), view, 'high');
    assembly.update(0, resolvePresentation(view, 'high'));
    const bone = assembly.figures[0]?.silhouetteBones[6];
    const material = bone?.material as THREE.MeshLambertMaterial;
    expect(material.transparent).toBe(true);

    const silhouetteView = createViewState({ figure: 'silhouette' });
    assembly.applyPresentation(resolvePresentation(silhouetteView, 'high'));
    assembly.update(1, resolvePresentation(silhouetteView, 'high'));
    expect(material.transparent).toBe(false);
    expect(material.opacity).toBe(1);
    expect(material.depthWrite).toBe(true);
  });
});

