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
import { resolvePresentation } from '../src/player/presentation';
import { createSceneAssembly, type SceneAssembly } from '../src/player/scene';
import { createViewState, type ViewState } from '../src/player/view-state';
import { POSE, makePlayerMaterial } from './helpers/player-package';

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
