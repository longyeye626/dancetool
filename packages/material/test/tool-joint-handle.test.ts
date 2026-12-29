/**
 * **关节手柄 overlay**（实施计划 **T24** · `@material/tool`）的回归用例。
 *
 * ⚠️ **判据分型**（审计 S2）：
 *   · **许可型**：命中测试选最近的关节 / 拖拽回调按序触发 / 挂载与卸载；
 *   · **拒绝型**：落在命中半径之外 → **不命中**（不是「命中最近的那个」）。
 * ⚠️ **本仓没有 jsdom** → 组件本体渲染不出来 → 这里验的是**纯逻辑**（命中 / 拖拽 / 挂载）。
 */
import * as THREE from 'three';
import { describe, expect, it } from 'vitest';

import { projectToScreen, type OverlayContext } from '../src/player/overlay';
import { readMaterial } from '../src/core/read';
import { createJointHandleHost, createJointHandleOverlay } from '../src/tool/index';
import {
  BASE_FRAME_COUNT,
  BASE_FPS,
  makeBaseMotion,
  makeBasePackage,
} from './helpers/base-package';

/** 视口尺寸（**像素**）。 */
const VIEWPORT = { width: 800, height: 600 };

/** `l_shoulder` 的关节号。 */
const L_SHOULDER = 5;

/** 造一个指针事件（**画布局部坐标**）—— 本仓没有 jsdom → 自己造最小替身。 */
function pointerEvent(x: number, y: number): PointerEvent {
  return { offsetX: x, offsetY: y } as unknown as PointerEvent;
}

/** 造一个 overlay 上下文（相机固定 → 投影可复算）。 */
function makeContext(frame: number): OverlayContext {
  const material = readMaterial(makeBasePackage(), makeBaseMotion(BASE_FRAME_COUNT));
  const camera = new THREE.PerspectiveCamera(50, VIEWPORT.width / VIEWPORT.height, 0.1, 100);
  camera.position.set(0, 1.5, 6);
  camera.lookAt(0, 0.5, 0);
  camera.updateMatrixWorld();
  return {
    material,
    time: frame / BASE_FPS,
    frame,
    scene: new THREE.Scene(),
    camera,
    viewport: VIEWPORT,
    project: (world) => projectToScreen(camera, VIEWPORT, world),
    unproject: (x, y, planeY) => {
      const ndc = new THREE.Vector3(
        (x / VIEWPORT.width) * 2 - 1,
        -(y / VIEWPORT.height) * 2 + 1,
        0.5,
      );
      ndc.unproject(camera);
      if (planeY === undefined) return { x: ndc.x, y: ndc.y, z: ndc.z };
      const origin = camera.position;
      const direction = ndc.clone().sub(origin);
      const t = Math.abs(direction.y) < 1e-9 ? 0 : (planeY - origin.y) / direction.y;
      return {
        x: origin.x + direction.x * t,
        y: planeY,
        z: origin.z + direction.z * t,
      };
    },
    requestRender: () => undefined,
  };
}

describe('共享层 · 关节手柄 overlay', () => {
  it('挂载后能取到手柄的屏幕位置（19 个关节 · 名字来自骨架）', () => {
    const material = readMaterial(makeBasePackage(), makeBaseMotion(BASE_FRAME_COUNT));
    const track = material.tracks[0];
    if (track === undefined || track.kind !== 'full') throw new Error('缺少 full 轨');
    const overlay = createJointHandleOverlay({ track });
    const ctx = makeContext(0);
    overlay.onAttach?.(ctx);

    const positions = overlay.handlePositions();
    expect(positions).toHaveLength(19);
    expect(positions[L_SHOULDER]?.jointName).toBe('l_shoulder');
    expect(positions[L_SHOULDER]?.jointIndex).toBe(L_SHOULDER);
  });

  it('命中测试选**最近**的关节；落在半径之外 → 不命中', () => {
    const material = readMaterial(makeBasePackage(), makeBaseMotion(BASE_FRAME_COUNT));
    const track = material.tracks[0];
    if (track === undefined || track.kind !== 'full') throw new Error('缺少 full 轨');
    const overlay = createJointHandleOverlay({ track, hitRadiusPx: 8 });
    const ctx = makeContext(0);
    overlay.onAttach?.(ctx);

    const target = overlay.handlePositions()[L_SHOULDER];
    if (target === undefined) throw new Error('缺少 l_shoulder 手柄');
    expect(overlay.hitTest(target.x, target.y)).toBe(L_SHOULDER);
    // ⚠️ **拒绝型**：离所有手柄都远 → **不命中**（不许「兜底命中最近的那个」）。
    expect(overlay.hitTest(target.x + 400, target.y + 300)).toBeUndefined();
  });

  it('拖拽：按下 → 拖动 → 抬起，**三个回调按序触发**且带关节号', () => {
    const material = readMaterial(makeBasePackage(), makeBaseMotion(BASE_FRAME_COUNT));
    const track = material.tracks[0];
    if (track === undefined || track.kind !== 'full') throw new Error('缺少 full 轨');
    const picked: number[] = [];
    const started: number[] = [];
    const dragged: Array<{ joint: number; x: number; y: number; z: number }> = [];
    const ended: number[] = [];
    const overlay = createJointHandleOverlay({
      track,
      onPick: (joint) => picked.push(joint),
      onDragStart: (joint) => started.push(joint),
      onDrag: (joint, position) => dragged.push({ joint, ...position }),
      onDragEnd: (joint) => ended.push(joint),
    });
    const ctx = makeContext(0);
    overlay.onAttach?.(ctx);
    const target = overlay.handlePositions()[L_SHOULDER];
    if (target === undefined) throw new Error('缺少 l_shoulder 手柄');

    overlay.onPointerDown?.(pointerEvent(target.x, target.y), ctx);
    expect(picked).toEqual([L_SHOULDER]);
    expect(started).toEqual([L_SHOULDER]);
    expect(overlay.draggingJoint).toBe(L_SHOULDER);

    overlay.onPointerMove?.(pointerEvent(target.x + 20, target.y + 10), ctx);
    expect(dragged).toHaveLength(1);
    expect(dragged[0]?.joint).toBe(L_SHOULDER);

    overlay.onPointerUp?.(pointerEvent(target.x + 20, target.y + 10), ctx);
    expect(ended).toEqual([L_SHOULDER]);
    expect(overlay.draggingJoint).toBeUndefined();
  });

  it('拖拽的 Y 分量**锁在关节当前的高度**（不破坏接地）', () => {
    const material = readMaterial(makeBasePackage(), makeBaseMotion(BASE_FRAME_COUNT));
    const track = material.tracks[0];
    if (track === undefined || track.kind !== 'full') throw new Error('缺少 full 轨');
    const dragged: Array<{ y: number }> = [];
    const overlay = createJointHandleOverlay({
      track,
      onDrag: (_joint, position) => dragged.push({ y: position.y }),
    });
    const ctx = makeContext(0);
    overlay.onAttach?.(ctx);
    const target = overlay.handlePositions()[L_SHOULDER];
    if (target === undefined) throw new Error('缺少 l_shoulder 手柄');
    const expectedY = track.getPosition(0, L_SHOULDER).y;

    overlay.onPointerDown?.(pointerEvent(target.x, target.y), ctx);
    overlay.onPointerMove?.(pointerEvent(target.x + 30, target.y + 30), ctx);
    expect(dragged).toHaveLength(1);
    expect(dragged[0]?.y).toBeCloseTo(expectedY, 6);
  });

  it('挂载 / 卸载走 **player 的 overlay 宿主**（`createOverlayHost`）', () => {
    const material = readMaterial(makeBasePackage(), makeBaseMotion(BASE_FRAME_COUNT));
    const track = material.tracks[0];
    if (track === undefined || track.kind !== 'full') throw new Error('缺少 full 轨');
    const host = createJointHandleHost();
    const overlay = createJointHandleOverlay({ track });

    overlay.mount(host);
    expect(host.get(overlay.id)).toBe(overlay);
    expect(host.list()).toHaveLength(1);

    overlay.unmount();
    expect(host.get(overlay.id)).toBeUndefined();
    expect(host.list()).toHaveLength(0);
  });

  it('**帧不在轨内** → 没有手柄（不是错误 · 成员还没入场）', () => {
    const material = readMaterial(makeBasePackage(), makeBaseMotion(BASE_FRAME_COUNT));
    const track = material.tracks[0];
    if (track === undefined || track.kind !== 'full') throw new Error('缺少 full 轨');
    const overlay = createJointHandleOverlay({ track });
    const ctx = makeContext(BASE_FRAME_COUNT + 5);
    overlay.onAttach?.(ctx);
    expect(overlay.handlePositions()).toHaveLength(0);
  });
});
