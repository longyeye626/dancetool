/**
 * **画布进容器的成功路径**（审计 **CD1 · P2**）—— **不许**把对外行为改掉。
 *
 * ⚠️ **守的是什么**：CD1 的修法是「把 `appendChild` **挪到**渲染器建好之后」
 *   → 必须守住「**成功路径下画布仍在容器里**」→ 否则就是**把修法做成了新缺陷**。
 *
 * ⚠️ **为什么 mock three**：本仓**没有 WebGL**（Node 环境）→ 成功路径**根本走不到**
 *   → 只把 `WebGLRenderer` 换成**一个假渲染器**（其余 three 一概不动）
 *   → 走的**仍是仓库里那份 `createPlayer`**。
 */
import { describe, expect, it, vi } from 'vitest';

vi.mock('three', async (importOriginal) => {
  const actual = await importOriginal<typeof import('three')>();
  /** 一个**假渲染器**（只做「建起来了」这件事）。 */
  class FakeWebGLRenderer {
    /** 渲染器绑的那张画布。 */
    readonly domElement: unknown;
    /**
     * 造一个假渲染器。
     *
     * @param parameters three 的构造参数
     */
    constructor(parameters: { readonly canvas?: unknown }) {
      this.domElement = parameters.canvas;
    }
    /** 画一帧（**空实现**）。 */
    render(): void {
      // 空实现（真渲染器要 WebGL）。
    }
    /** 释放（**空实现**）。 */
    dispose(): void {
      // 空实现。
    }
  }
  return { ...actual, WebGLRenderer: FakeWebGLRenderer };
});

const { createPlayer } = await import('../src/player/player');
const { makePlayerMaterial } = await import('./helpers/player-package');

/** 一个**假画布**。 */
class FakeCanvas {
  /** 宽（**像素**）。 */
  width = 0;
  /** 高（**像素**）。 */
  height = 0;
  /** 监听器（按类型记）。 */
  private readonly listeners = new Map<string, Array<(event: unknown) => void>>();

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

  /**
   * 假画布**拿不到**上下文（本文件不需要真上下文 —— 渲染器是假的）。
   *
   * @returns 恒为 `null`
   */
  getContext(): null {
    return null;
  }
}

/** 一个**假文档**。 */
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

/** 一个**假容器**。 */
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

describe('Player · 画布进容器的成功路径（审计 CD1 · P2）', () => {
  it('渲染器建好 → 画布**才**进容器（且**就在**容器里）', () => {
    const container = new FakeContainer();
    const player = createPlayer({
      material: makePlayerMaterial(),
      container: container as unknown as HTMLElement,
    });
    const element = player.getCanvas();
    expect(container.children).toHaveLength(1);
    expect(container.children[0]).toBe(element as unknown as FakeCanvas);
    player.dispose();
  });

  it('**再调一次** `getCanvas()` → 还是**同一张**画布（不重复挂）', () => {
    const container = new FakeContainer();
    const player = createPlayer({
      material: makePlayerMaterial(),
      container: container as unknown as HTMLElement,
    });
    const first = player.getCanvas();
    const second = player.getCanvas();
    expect(second).toBe(first);
    expect(container.children).toHaveLength(1);
    player.dispose();
  });
});
