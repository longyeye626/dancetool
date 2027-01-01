/**
 * **Player** —— 共享渲染器的对外 API（`实施方案.md` §4.5）。
 *
 * ⚠️ **T09 的边界**（审计 §7I / §7J / §7K）：
 *   本棒做的是**出画**（`renderAt` 真的把画面算出来并交给渲染器）、**相机 6 模式**的摆位、
 *   **深度线索四层**的逐层施加、**镜像语义**的施加，以及「同 (t, material, viewState, view) 同结果」的
 *   **出画侧**保证（R9 / `AGENTS.md` §3.4 规则 4：渲染结果必须是 `schema_version` 的纯函数）。
 *   **T10**（视觉基线 / 门禁 ① / 镜像守门 ①）**不在本棒**。
 *
 * ⚠️ **无 WebGL 环境的口径（T08 写死）**：
 *   · `createPlayer` **只做装配** → **完全不碰 DOM** → 在无 DOM / 无 WebGL 的环境
 *     （Node、单测）**照常创建成功**；
 *   · **canvas 与 WebGL 渲染器懒创建**（第一次 `getCanvas()` 时）；
 *     无 DOM → 抛 `PlayerError('no-dom')`；有 DOM 但拿不到 WebGL 上下文 → 抛
 *     `PlayerError('webgl-unavailable')` —— **不静默降级**成「一个空画布」；
 *   · 指针 / 键盘事件**由宿主转发**给 Overlay（canvas 存在时自动挂上监听）。
 *
 * ⚠️ **`renderAt` 不读时钟、不用随机数、不累加**（`AGENTS.md` §9）：
 *   一切**由 `t` 推导** → 同一个 `t` 连续调两次 → **逐位相同**的结果。
 */
import * as THREE from 'three';

import type { DeviceTier, Material as MaterialPackage } from '@material/material/core/model';

import { resolveCameraPose, type CameraMode, type CameraPose } from './camera.js';
import { PlayerError } from './errors.js';
import {
  createOverlayHost,
  projectToScreen,
  unprojectFromScreen,
  type Overlay,
  type OverlayContext,
  type OverlayHost,
} from './overlay.js';
import {
  resolveFraming,
  resolveFramingMode,
  resolvePresentation,
  type FramingConfig,
  type FramingMode,
} from './presentation.js';
import type { RenderPlan } from './render-plan.js';
import { createSceneAssembly, type SceneAssembly } from './scene.js';
import { createTransport, frameAt, type Transport } from './transport.js';
import { createViewState, type ViewState } from './view-state.js';

/** 视图配置（`ViewConfig`）。 */
export interface ViewConfig {
  /** 画面比例（`'auto'` = 由视口 / 档位解析）。 */
  aspect: 'auto' | '16:9' | '9:16' | '1:1';
  /** 构图模式（`'auto'` = 竖屏留白、横屏撑满）。 */
  framing: 'auto' | 'full' | 'portrait_pad';
  /** 相机档位（**六种**：`front` / `back` / `side` / `top` / `free` / `follow`）。 */
  camera: CameraMode;
}

/**
 * 创建 Player 的选项。
 */
export interface PlayerOptions {
  /** 运行时素材包（读包路径的产物）。 */
  readonly material: MaterialPackage;
  /**
   * 画布容器（**可选**）。
   *
   * ⚠️ **T08 起可选**：装配层**不需要 DOM** → 无 DOM 的环境（Node、单测）也能创建 Player；
   *   要**出画**时必须给容器（或让宿主提供 `ownerDocument`）→ 否则 `getCanvas()` 抛
   *   `PlayerError('no-dom')`。
   */
  readonly container?: HTMLElement;
  /** 时间轴（不给就新建一个）。 */
  readonly transport?: Transport;
  /** 全局观看状态（不给就新建一个）。 */
  readonly viewState?: ViewState;
  /** 视图配置的初始值。 */
  readonly view?: Partial<ViewConfig>;
  /** 设备档位（不给 = `'mid'`）。 */
  readonly deviceTier?: DeviceTier;
  /** 初始 Overlay 列表。 */
  readonly overlays?: readonly Overlay[];
  /** 是否自动播放（**只是置一个标志**；时间推进仍靠宿主调 `transport.tick`）。 */
  readonly autoplay?: boolean;
  /** 就绪回调（**装配完成时同步调用**一次）。 */
  readonly onReady?: () => void;
  /** 出错回调。 */
  readonly onError?: (e: Error) => void;
}

/** Player 的事件负载（**禁 `any`** —— 审计 P2-7）。 */
export interface PlayerEvents {
  /** 时间推进（`renderAt` 每次调用后广播）。 */
  time: { t: number; frame: number };
  /** 视图配置变化。 */
  viewchange: ViewConfig;
  /** 就绪。 */
  ready: undefined;
  /** 出错。 */
  error: Error;
}

/**
 * **Player** —— 共享渲染器的对外 API。
 */
export interface Player {
  /** 时间轴（**宿主驱动**）。 */
  readonly transport: Transport;
  /** 全局观看状态。 */
  readonly viewState: ViewState;
  /**
   * 推进到某个时间（**由 `t` 推导**）并**出画**。
   *
   * ⚠️ **纯函数**（R9）：同一个 `(t, material, viewState, view)` → **逐位相同**的结果。
   *   ⚠️ **不读时钟、不用随机数、不累加**（`AGENTS.md` §9）。
   *   ⚠️ **插值只读 `transport.interpolation`**（审计 AD6 · P3）。
   *
   * @param t 时间（秒）
   */
  renderAt(t: number): void;
  /**
   * 设置渲染尺寸（**像素**）。
   *
   * @param width 宽（像素）
   * @param height 高（像素）
   */
  setRenderSize(width: number, height: number): void;
  /**
   * 取 canvas（**懒创建**：canvas 与 WebGL 渲染器都在第一次调用时建）。
   *
   * @returns canvas 元素
   * @throws {PlayerError} 无 DOM（`'no-dom'`）或无 WebGL（`'webgl-unavailable'`）
   */
  getCanvas(): HTMLCanvasElement;
  /** 按容器尺寸重设渲染尺寸（**需要容器**）。 */
  resize(): void;
  /**
   * 改视图配置。
   *
   * @param patch 要改的字段
   */
  setView(patch: Partial<ViewConfig>): void;
  /** 当前视图配置。 */
  getView(): ViewConfig;
  /**
   * 当前构图参数（**只读扩展**）。
   *
   * ⚠️ **为什么加它**：导出（工具离线渲染）与实时渲染**共用同一个 `resolveFraming`**
   *   （R10：同一份代码）→ 宿主需要能**读到**解析后的构图参数。
   */
  getFraming(): { framing: FramingConfig; mode: FramingMode };
  /**
   * 改相机档位（**六种机位**）。
   *
   * @param mode 相机档位
   */
  setCamera(mode: CameraMode): void;
  /**
   * 当前机位（**世界坐标**；`renderAt` 之后有效）。
   */
  getCameraPose(): CameraPose | undefined;
  /**
   * 当前帧的**渲染计划**（**纯计算**的产物；**无 WebGL 也能拿到**）。
   *
   * ⚠️ **这是「人工左右核对」的唯一依据**（审计 AF9）：
   *   计划里有每个关节的**屏幕坐标**（像素）与**绘制参数**（画家序 / 线宽 / 明度 / 压暗 / 颜色）。
   */
  getRenderPlan(): RenderPlan;
  /**
   * 把某个关节投影到屏幕（**像素**；**不需要 WebGL**）。
   *
   * @param memberId 成员 id
   * @param jointName 关节名
   * @returns 屏幕坐标 + 是否在相机前方
   * @throws {PlayerError} 该成员 / 该关节不在当前帧里（`'invalid-argument'`）
   */
  projectJoint(
    memberId: string,
    jointName: string,
  ): { x: number; y: number; visible: boolean };
  /**
   * 设置可见成员。
   *
   * @param ids 成员 id 列表；`'all'` = 全部可见
   */
  setVisibleMembers(ids: string[] | 'all'): void;
  /** 当前可见的成员 id。 */
  getVisibleMembers(): string[];
  /**
   * 挂载一个 Overlay。
   *
   * @param overlay Overlay
   */
  addOverlay(overlay: Overlay): void;
  /**
   * 卸载一个 Overlay。
   *
   * @param id Overlay id
   */
  removeOverlay(id: string): void;
  /**
   * 查一个 Overlay。
   *
   * @param id Overlay id
   * @returns Overlay（没有则是 `undefined`）
   */
  getOverlay(id: string): Overlay | undefined;
  /**
   * 订阅事件。
   *
   * @param event 事件名
   * @param cb 回调
   * @returns 退订函数
   */
  on<K extends keyof PlayerEvents>(event: K, cb: (e: PlayerEvents[K]) => void): () => void;
  /** 释放（**幂等**）。 */
  dispose(): void;
}

/**
 * 创建 Player（**装配层**）。
 *
 * @param opts 选项
 * @returns Player
 */
export function createPlayer(opts: PlayerOptions): Player {
  const material = opts.material;
  const tier: DeviceTier = opts.deviceTier ?? 'mid';
  const transport = opts.transport ?? createTransport(material);
  const viewState = opts.viewState ?? createViewState();
  const container = opts.container;

  let presentation = resolvePresentation(viewState, tier);
  const assembly: SceneAssembly = createSceneAssembly(material, presentation);
  let view: ViewConfig = {
    aspect: 'auto',
    framing: 'auto',
    camera: 'front',
    ...(opts.view ?? {}),
  };

  const overlayHost: OverlayHost = createOverlayHost();
  const listeners: Record<keyof PlayerEvents, Array<(e: never) => void>> = {
    time: [],
    viewchange: [],
    ready: [],
    error: [],
  };

  let renderWidth = 1280;
  let renderHeight = 720;
  // ⚠️ **视口是否「已知」**（审计 AD5 · P2）：`resolveFraming` 的 `'auto'` 有**两条**解析口径 ——
  //   「宿主给了视口 → 按视口比例」/「没给视口 → 按档位默认」（`实施方案.md` §4.6）。
  //   → 只有宿主**明确给了尺寸**（`setRenderSize` / 有容器的构造）才算「视口已知」；
  //     否则一律走档位默认（`low` → 9:16，`mid` / `high` → 16:9）。
  let viewportKnown = false;
  let visibleMembers: string[] | 'all' = 'all';
  let canvas: HTMLCanvasElement | undefined;
  let renderer: THREE.WebGLRenderer | undefined;
  let disposed = false;

  // ⚠️ **上一次渲染的帧号与帧内小数部分**（供「呈现参数变了 → 用新参数重算当前帧」用）。
  let lastFrame: number | undefined;
  let lastFraction = 0;
  let lastPlan: RenderPlan | undefined;
  let lastPose: CameraPose | undefined;

  /**
   * **当前构图参数**（**惰性求值** —— 每次调用现算）。
   *
   * ⚠️ **为什么惰性而不是「事件重算」**（审计 AD5 · P2）：
   *   原实现只在 `setView()` 里重算 → 「构图取决于**有没有碰过 setView`」，
   *   竖屏手机上比例仍是 16:9（人偶被裁、留白反了）**且不报错**。
   *   → 视口是**纯输入**（`view.aspect` / 档位 / 视口），构图是它的**纯函数** →
   *     **读的时候现算** → 任何一处改了视口都自动生效，**不可能漏算**。
   *
   * @returns 构图参数与构图模式
   */
  function currentFraming(): { framing: FramingConfig; mode: FramingMode } {
    const viewport = viewportKnown ? { width: renderWidth, height: renderHeight } : undefined;
    const framing = resolveFraming(view.aspect, tier, viewport);
    return { framing, mode: resolveFramingMode(view.framing, framing.aspect) };
  }

  /** 广播事件。 */
  function emit<K extends keyof PlayerEvents>(event: K, payload: PlayerEvents[K]): void {
    for (const cb of [...listeners[event]] as Array<(e: PlayerEvents[K]) => void>) cb(payload);
  }

  /**
   * **算一帧并把它施加到场景上**（**纯计算** —— 一切由 `frame` 与入参推导）。
   *
   * ⚠️ **顺序（审计 AE9 · P3 · §7K.1 第 ③ 条）**：
   *   ① `assembly.update()`（**可见性在这里定**）→ ② 摆相机 → ③ 算渲染计划 → ④ 执行计划。
   *   → `setPresentation` 与 `renderAt` 之间**保证 `figure.update()` 已经跑过**。
   *
   * @param frame 全局帧号
   * @param fraction 帧内小数部分（0 ~ 1）
   * @returns 渲染计划
   */
  function computeFrame(frame: number, fraction: number): RenderPlan {
    // ⚠️ **插值只读 `transport.interpolation`**（审计 AD6 · P3）—— 没有第二个真相源。
    assembly.update(frame, presentation, {
      fraction,
      interpolation: transport.interpolation,
    });
    const framing = currentFraming();
    const pose = resolveCameraPose(view.camera, material, frame, framing.framing.figureHeightRatio);
    assembly.setCameraPose(pose, presentation.mirror);
    const plan = assembly.buildPlan(frame, presentation, presentation.mirror, pose, {
      width: renderWidth,
      height: renderHeight,
    });
    assembly.applyPlan(plan);
    lastFrame = frame;
    lastFraction = fraction;
    lastPlan = plan;
    lastPose = pose;
    return plan;
  }

  /** 构造 Overlay 上下文（**每帧一份**，保证 `time` / `frame` 是当帧的）。 */
  function overlayContext(time: number, frame: number): OverlayContext {
    return {
      material,
      time,
      frame,
      scene: assembly.scene,
      camera: assembly.camera,
      viewport: { width: renderWidth, height: renderHeight },
      project: (world) => projectToScreen(assembly.camera, { width: renderWidth, height: renderHeight }, world),
      unproject: (x, y, planeY) =>
        unprojectFromScreen(assembly.camera, { width: renderWidth, height: renderHeight }, x, y, planeY),
      requestRender: () => {
        // ⚠️ **宿主驱动**：共享层不自己跑渲染循环（`AGENTS.md` §4「时钟由宿主注入」）。
        //   这里只**转达**一个「该重画了」的信号 —— 具体由宿主决定何时画。
        emit('time', { t: time, frame });
      },
    };
  }

  /** 把可见成员应用到人偶上。 */
  function applyVisibleMembers(): void {
    for (const figure of assembly.figures) {
      figure.setVisible(visibleMembers === 'all' || visibleMembers.includes(figure.memberId));
    }
  }

  // 有容器 → **用容器尺寸**作为初始视口（审计 AD5 · P2 的落点 ②）。
  //   容器尺寸为 0（尚未布局）时**不**当作「视口已知」→ 仍走档位默认分支。
  if (container !== undefined && container.clientWidth > 0 && container.clientHeight > 0) {
    renderWidth = container.clientWidth;
    renderHeight = container.clientHeight;
    viewportKnown = true;
  }
  // 相机宽高比始终跟着**渲染尺寸**走（构图是视口的纯函数）。
  assembly.setViewport(renderWidth, renderHeight);

  // ViewState 变化 → 重新解析呈现参数并应用（**用户设置 > 档位默认**）。
  const unsubscribeViewState = viewState.on(() => {
    presentation = resolvePresentation(viewState, tier);
    assembly.applyPresentation(presentation);
    // ⚠️ **AE9 的调用顺序**（审计 §7K.1 第 ③ 条）：`applyPresentation()` 之后
    //   **必须用新参数重算当前帧** → 否则「被省略」的关节球会被画出来（**且不报错**）。
    if (lastFrame !== undefined) computeFrame(lastFrame, lastFraction);
  });

  for (const overlay of opts.overlays ?? []) {
    overlayHost.add(overlay);
    overlay.onAttach?.(overlayContext(transport.time, transport.frame));
  }

  const player: Player = {
    transport,
    viewState,
    renderAt(t: number): void {
      assertAlive();
      const frame = frameAt(t, transport.fps, material.choreo.frame_count);
      // ⚠️ **帧内小数部分**（线性插值用；`'none'` 时被忽略）。
      const raw = t * transport.fps - frame;
      const fraction = raw > 0 && raw < 1 ? raw : 0;
      computeFrame(frame, fraction);
      const ctx = overlayContext(t, frame);
      for (const overlay of overlayHost.list()) overlay.onUpdate?.(ctx);
      // ⚠️ **出画**：渲染器存在时（宿主调过 `getCanvas()`）才画 —— 无 DOM 的环境**不抛错**。
      if (renderer !== undefined) renderer.render(assembly.scene, assembly.camera);
      emit('time', { t, frame });
    },
    setRenderSize(width: number, height: number): void {
      assertAlive();
      if (!Number.isFinite(width) || !Number.isFinite(height) || width <= 0 || height <= 0) {
        throw new PlayerError('invalid-argument', `渲染尺寸必须是正数，收到 ${width}×${height}`);
      }
      renderWidth = width;
      renderHeight = height;
      // ⚠️ **视口已知** → `'auto'` 的构图按**新视口**重新解析（审计 AD5 · P2）。
      //   （构图本身是惰性求值的 → 这里只更新输入，不需要就地重算。）
      viewportKnown = true;
      assembly.setViewport(width, height);
      if (canvas !== undefined) {
        canvas.width = width;
        canvas.height = height;
      }
      // 视口变了 → **相机距离与渲染计划**跟着变（构图是视口的纯函数）。
      if (lastFrame !== undefined) computeFrame(lastFrame, lastFraction);
    },
    getCanvas(): HTMLCanvasElement {
      assertAlive();
      if (canvas !== undefined) return canvas;
      const doc = container?.ownerDocument ?? (typeof document === 'undefined' ? undefined : document);
      if (doc === undefined) {
        throw new PlayerError(
          'no-dom',
          '当前环境没有 DOM（Node / Worker / SSR）—— 取不到 canvas；' +
            '装配层不受影响（renderAt 仍然可用），但出画需要浏览器环境。',
        );
      }
      const element = doc.createElement('canvas');
      element.width = renderWidth;
      element.height = renderHeight;
      try {
        // ⚠️ **懒创建渲染器**（T08 的口径）：拿不到 WebGL 上下文就**抛错**，不静默降级。
        renderer = new THREE.WebGLRenderer({ canvas: element });
      } catch (error) {
        // ⚠️ **错误路径上不许留下孤儿画布**（审计 **CD1 · P2**）：
        //   画布**先挂进容器、后建渲染器** → 建渲染器失败时画布**已经进了容器**
        //   → 而宿主侧的画布引用**拿不到**（`getCanvas()` 抛错 → 引用仍是 `undefined`）
        //   → 清理时 `playerCanvas?.remove()` 是**空操作**
        //   → **每次会话重建多留一张孤儿画布**（DOM 里无界增长 · 且**不报错**）。
        //   → 现在**建好渲染器才进容器** → 失败路径**不留画布**。
        //   （three 的 `WebGLRenderer` **不要求** canvas 已在 DOM 里 → 挪动顺序不影响成功路径。）
        throw new PlayerError(
          'webgl-unavailable',
          `拿不到 WebGL 上下文（${String(error)}）—— 本环境不能出画；` +
            '装配层仍可用（renderAt 仍然推进姿态）。',
        );
      }
      canvas = element;
      // ⚠️ **成功才进容器**（审计 **CD1 · P2**）：见上面 catch 块的说明。
      container?.appendChild(element);
      attachDomListeners(doc, element);
      return element;
    },
    resize(): void {
      assertAlive();
      if (container === undefined) {
        throw new PlayerError('invalid-argument', '没有容器 —— 无法按容器尺寸自适应（请用 setRenderSize）');
      }
      player.setRenderSize(container.clientWidth, container.clientHeight);
    },
    setView(patch: Partial<ViewConfig>): void {
      assertAlive();
      view = { ...view, ...patch };
      // ⚠️ **不再就地重算构图**（审计 AD5 · P2）：构图是 `(view.aspect, 档位, 视口)` 的纯函数
      //   → 由 `getFraming()` **惰性求值** → 这里改完视图配置，读的时候自然是新的。
      emit('viewchange', { ...view });
      // 机位变了 → **重算当前帧**（六种机位的摆位立刻生效）。
      if (lastFrame !== undefined) computeFrame(lastFrame, lastFraction);
    },
    getView(): ViewConfig {
      return { ...view };
    },
    getFraming(): { framing: FramingConfig; mode: FramingMode } {
      const current = currentFraming();
      return { framing: { ...current.framing }, mode: current.mode };
    },
    setCamera(mode: CameraMode): void {
      assertAlive();
      view.camera = mode;
      emit('viewchange', { ...view });
      // 机位换了 → **重算当前帧**（摆位立刻生效）。
      if (lastFrame !== undefined) computeFrame(lastFrame, lastFraction);
    },
    getCameraPose(): CameraPose | undefined {
      return lastPose;
    },
    getRenderPlan(): RenderPlan {
      assertAlive();
      if (lastPlan === undefined) {
        computeFrame(frameAt(0, transport.fps, material.choreo.frame_count), 0);
      }
      // ⚠️ 上面的分支保证 `lastPlan` 非空（`computeFrame` 一定会写它）。
      return lastPlan as RenderPlan;
    },
    projectJoint(
      memberId: string,
      jointName: string,
    ): { x: number; y: number; visible: boolean } {
      assertAlive();
      const plan = player.getRenderPlan();
      for (const joint of plan.joints) {
        if (joint.memberId === memberId && joint.jointName === jointName) {
          return { x: joint.x, y: joint.y, visible: joint.visible };
        }
      }
      throw new PlayerError(
        'invalid-argument',
        `成员 ${memberId} 的关节 ${jointName} 不在当前帧里（成员没入场，或关节名不在包内）`,
      );
    },
    setVisibleMembers(ids: string[] | 'all'): void {
      assertAlive();
      visibleMembers = ids === 'all' ? 'all' : [...ids];
      applyVisibleMembers();
      if (lastFrame !== undefined) computeFrame(lastFrame, lastFraction);
    },
    getVisibleMembers(): string[] {
      if (visibleMembers === 'all') return assembly.figures.map((figure) => figure.memberId);
      return [...visibleMembers];
    },
    addOverlay(overlay: Overlay): void {
      assertAlive();
      overlayHost.add(overlay);
      overlay.onAttach?.(overlayContext(transport.time, transport.frame));
    },
    removeOverlay(id: string): void {
      assertAlive();
      overlayHost.remove(id);
    },
    getOverlay(id: string): Overlay | undefined {
      return overlayHost.get(id);
    },
    on<K extends keyof PlayerEvents>(event: K, cb: (e: PlayerEvents[K]) => void): () => void {
      const bucket = listeners[event] as Array<(e: PlayerEvents[K]) => void>;
      bucket.push(cb);
      return () => {
        const index = bucket.indexOf(cb);
        if (index >= 0) bucket.splice(index, 1);
      };
    },
    dispose(): void {
      if (disposed) return;
      disposed = true;
      unsubscribeViewState();
      overlayHost.detachAll();
      detachDomListeners();
      assembly.dispose();
      renderer?.dispose();
      renderer = undefined;
      canvas = undefined;
    },
  };

  if (opts.autoplay === true) transport.play();
  opts.onReady?.();
  emit('ready', undefined);

  return player;

  /** 已释放的播放器上继续调用 → 抛错（不静默）。 */
  function assertAlive(): void {
    if (disposed) throw new PlayerError('disposed', '播放器已释放');
  }

  /** 挂上 DOM 事件转发（指针 → Overlay；键盘 → Overlay）。 */
  function attachDomListeners(doc: Document, element: HTMLCanvasElement): void {
    element.addEventListener('pointerdown', onPointerDown);
    element.addEventListener('pointermove', onPointerMove);
    element.addEventListener('pointerup', onPointerUp);
    doc.addEventListener('keydown', onKeyDown);
  }

  /** 摘掉 DOM 事件转发。 */
  function detachDomListeners(): void {
    if (canvas === undefined) return;
    canvas.removeEventListener('pointerdown', onPointerDown);
    canvas.removeEventListener('pointermove', onPointerMove);
    canvas.removeEventListener('pointerup', onPointerUp);
    const doc = container?.ownerDocument ?? (typeof document === 'undefined' ? undefined : document);
    doc?.removeEventListener('keydown', onKeyDown);
  }

  /** 指针事件转发。 */
  function onPointerDown(event: PointerEvent): void {
    overlayHost.forward('pointerdown', event, overlayContext(transport.time, transport.frame));
  }

  /** 指针事件转发。 */
  function onPointerMove(event: PointerEvent): void {
    overlayHost.forward('pointermove', event, overlayContext(transport.time, transport.frame));
  }

  /** 指针事件转发。 */
  function onPointerUp(event: PointerEvent): void {
    overlayHost.forward('pointerup', event, overlayContext(transport.time, transport.frame));
  }

  /** 键盘事件转发。 */
  function onKeyDown(event: KeyboardEvent): void {
    overlayHost.forward('keydown', event, overlayContext(transport.time, transport.frame));
  }
}
