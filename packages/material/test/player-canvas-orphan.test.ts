/**
 * **画布入容器的时机**（审计 **CD1 · P2**）—— **错误路径上的孤儿画布**。
 *
 * ⚠️ **判据分型**：
 *   · 「拿不到 WebGL 上下文 → 抛 `PlayerError('webgl-unavailable')`」= **拒绝型**；
 *   · 「失败时**容器里不许留画布**」= **许可型**（断言「子节点数 = 0」· **不是**「不许抛」）。
 *
 * ⚠️ **病灶（原写法）**：`getCanvas()` **先** `container.appendChild(element)`
 *   **再** `new THREE.WebGLRenderer(...)` → 建渲染器抛错时**画布已经进了容器**
 *   → 而宿主侧的画布引用**拿不到**（`getCanvas()` 抛错 → 引用仍是 `undefined`）
 *   → 清理时 `playerCanvas?.remove()` 是**空操作**
 *   → **每次会话重建多留一张孤儿画布**（DOM 里无界增长 · **且不报错**）。
 *
 * ⚠️ **本仓没有 jsdom** → 这里造一个**假 DOM**（容器 + 画布 + 文档）→ 走**真的** `createPlayer`
 *   与**真的** three（**不 mock**）→ 失败路径是**真失败**。
 */
import { describe, expect, it } from 'vitest';

import { PlayerError } from '../src/player/errors';
import { createPlayer } from '../src/player/player';
import { makePlayerMaterial } from './helpers/player-package';

/**
 * 一个**假画布**（three 的构造器只要这几个成员）。
 *
 * ⚠️ **为什么不给 `getContext` 一个真上下文**：本测试要的就是**拿不到 WebGL**。
 */
class FakeCanvas {
  /** 宽（**像素**）。 */
  width = 0;
  /** 高（**像素**）。 */
  height = 0;
  /** 监听器（按类型记）。 */
  private readonly listeners = new Map<string, Array<(event: unknown) => void>>();

  /**
   * 挂一个监听器（three 会挂 `webglcontextlost` 等三个）。
   *
   * @param type 事件类型
   * @param listener 回调
   */
  addEventListener(type: string, listener: (event: unknown) => void): void {
    const list = this.listeners.get(type) ?? [];
    list.push(listener);
    this.listeners.set(type, list);
  }

  /**
   * 摘一个监听器。
   *
   * @param type 事件类型
   * @param listener 回调
   */
  removeEventListener(type: string, listener: (event: unknown) => void): void {
    const list = this.listeners.get(type) ?? [];
    this.listeners.set(type, list.filter((item) => item !== listener));
  }

  /**
   * **拿不到 WebGL 上下文**（本测试环境就是没有 WebGL）。
   *
   * @returns 恒为 `null`
   */
  getContext(): null {
    return null;
  }
}

/** 一个**假文档**（`createElement` + 键盘监听）。 */
class FakeDocument {
  /** 监听器（按类型记）。 */
  private readonly listeners = new Map<string, Array<(event: unknown) => void>>();

  /**
   * 造一个元素。
   *
   * @param _tag 标签名（本测试只造画布）
   * @returns 假画布
   */
  createElement(_tag: string): FakeCanvas {
    return new FakeCanvas();
  }

  /**
   * 挂一个监听器。
   *
   * @param type 事件类型
   * @param listener 回调
   */
  addEventListener(type: string, listener: (event: unknown) => void): void {
    const list = this.listeners.get(type) ?? [];
    list.push(listener);
    this.listeners.set(type, list);
  }

  /**
   * 摘一个监听器。
   *
   * @param type 事件类型
   * @param listener 回调
   */
  removeEventListener(type: string, listener: (event: unknown) => void): void {
    const list = this.listeners.get(type) ?? [];
    this.listeners.set(type, list.filter((item) => item !== listener));
  }
}

/** 一个**假容器**（记录挂进来的子节点 —— 这正是病灶要看的那个数）。 */
class FakeContainer {
  /** 挂进来的子节点（**画布**）。 */
  readonly children: FakeCanvas[] = [];
  /** 所属文档。 */
  readonly ownerDocument = new FakeDocument();
  /** 容器宽（**像素**）。 */
  clientWidth = 640;
  /** 容器高（**像素**）。 */
  clientHeight = 260;

  /**
   * 挂一个子节点。
   *
   * @param child 子节点
   * @returns 子节点
   */
  appendChild(child: FakeCanvas): FakeCanvas {
    this.children.push(child);
    return child;
  }
}

describe('Player · 画布入容器的时机（审计 CD1 · P2）', () => {
  it('拿不到 WebGL 上下文 → **抛 PlayerError（code = webgl-unavailable）**（不静默降级）', () => {
    const container = new FakeContainer();
    const player = createPlayer({
      material: makePlayerMaterial(),
      container: container as unknown as HTMLElement,
    });
    let caught: unknown;
    try {
      player.getCanvas();
    } catch (error) {
      caught = error;
    }
    expect(caught).toBeInstanceOf(PlayerError);
    expect((caught as PlayerError).code).toBe('webgl-unavailable');
    player.dispose();
  });

  it('**失败时容器里不留画布**（错误路径上的孤儿画布 → CD1 的病灶）', () => {
    const container = new FakeContainer();
    const player = createPlayer({
      material: makePlayerMaterial(),
      container: container as unknown as HTMLElement,
    });
    expect(() => player.getCanvas()).toThrow(PlayerError);
    // ⚠️ **这一条就是 CD1 的判据**：原来这里会是 **1**（画布先挂了 → 摘不掉）。
    expect(container.children).toHaveLength(0);
    player.dispose();
  });

  it('**失败后不留残留**：反复调 `getCanvas()` 也不累积画布', () => {
    const container = new FakeContainer();
    const player = createPlayer({
      material: makePlayerMaterial(),
      container: container as unknown as HTMLElement,
    });
    for (let round = 0; round < 3; round += 1) {
      expect(() => player.getCanvas()).toThrow(PlayerError);
    }
    expect(container.children).toHaveLength(0);
    player.dispose();
  });
});
