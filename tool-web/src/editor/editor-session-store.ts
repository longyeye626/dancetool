/**
 * **编辑台会话的稳定载体**（工具端私有 · 实施计划 **T22**）—— 审计 **BO6 · P3**。
 *
 * ⚠️ **为什么要有它**：原先 `useEditorSession()` **每次渲染都返回一个新对象字面量**
 *   → `session` 的**身份每帧都变** → 依赖它的 `useEffect(…, [session])` **每帧退订 + 重订**
 *   （源视频面板的 `transport.on('change')` 订阅被反复重建）·
 *   `useMemo(…, [material, session])` **每帧重算**（队形图）。
 *   → 现在会话对象由**本载体持有**：**素材 + 画布容器换掉才换一份**，
 *     **帧号 / 播放状态 / 机位的变化只改值、不改身份** → 订阅**只注册一次**。
 * ⚠️ **值怎么拿**：`frame` / `playing` / `camera` 是**取值器**（getter）
 *   → 每次读都拿到**当前值**，而对象**身份不变**。
 * ⚠️ **没有 jsdom**（本仓**不新增依赖**）→ 本载体是**纯逻辑**（不碰 DOM）→ **可单测**。
 */
import type { CameraMode, Player, Transport } from '@material/material/player';

/**
 * **编辑台会话**（界面各面板共享的那一份）。
 *
 * ⚠️ **身份稳定**（审计 **BO6 · P3**）：同一个会话对象在**多帧之间**是**同一份**
 *   （靠 `useRef` 持有载体 + 取值器读当前值）。
 */
export interface EditorSession {
  /** 时间轴（**宿主驱动** · 唯一的时间来源）。 */
  readonly transport: Transport;
  /** 人偶渲染器（**共享渲染器** · R10）。 */
  readonly player: Player;
  /** 当前**全局帧号**（由共享层 `frameAt` 换算）。 */
  readonly frame: number;
  /** 帧率（帧/秒）。 */
  readonly fps: number;
  /** 总帧数。 */
  readonly frameCount: number;
  /** 时长（**秒**）。 */
  readonly duration: number;
  /** 是否在播。 */
  readonly playing: boolean;
  /** 当前机位。 */
  readonly camera: CameraMode;
  /** 播放 / 暂停。 */
  toggle(): void;
  /** 定位到某个时间（**秒**）。 */
  seek(timeSeconds: number): void;
  /** 改机位（**人偶画布**用；队形图的方向**不受**它影响）。 */
  setCamera(camera: CameraMode): void;
}

/**
 * **编辑台会话载体**（持有**一份**会话对象 —— 身份跨帧不变）。
 */
export interface EditorSessionStore {
  /** 当前会话（**没就绪时是 `null`**）。 */
  readonly session: EditorSession | null;
  /** 当前帧号（**全局帧号**）。 */
  readonly frame: number;
  /**
   * 挂载会话（素材 + 画布容器就位时调用）。
   *
   * @param transport 时间轴（**宿主驱动**）
   * @param player 人偶渲染器（**共享渲染器**）
   * @param frameCount 总帧数
   * @returns 新建的会话（**身份从这一刻起固定**）
   */
  attach(transport: Transport, player: Player, frameCount: number): EditorSession;
  /** 卸载会话（素材 / 容器换掉或组件卸载时调用）。 */
  detach(): void;
  /**
   * 更新当前帧号。
   *
   * @param frame 当前**全局帧号**
   */
  updateFrame(frame: number): void;
  /**
   * 更新播放状态。
   *
   * @param playing 是否在播
   */
  updatePlaying(playing: boolean): void;
  /**
   * 更新机位。
   *
   * @param camera 当前机位
   */
  updateCamera(camera: CameraMode): void;
}

/**
 * 建一个**会话载体**（持有**一份**会话对象）。
 *
 * ⚠️ **为什么值可变、身份不可变**：面板要拿到**当前**的帧号 / 播放状态，
 *   但**不许**因为帧号变了就换一份会话对象（→ 订阅与 memo 每帧失效）。
 *   → 值走**取值器**（getter）· 身份靠**本载体**持有。
 *
 * @returns 会话载体
 */
export function createEditorSessionStore(): EditorSessionStore {
  let transport: Transport | null = null;
  let player: Player | null = null;
  let frame = 0;
  let frameCount = 0;
  let playing = false;
  let camera: CameraMode = 'front';
  let session: EditorSession | null = null;

  return {
    get session(): EditorSession | null {
      return session;
    },
    get frame(): number {
      return frame;
    },
    attach(nextTransport: Transport, nextPlayer: Player, nextFrameCount: number): EditorSession {
      transport = nextTransport;
      player = nextPlayer;
      frameCount = nextFrameCount;
      frame = 0;
      playing = false;
      camera = 'front';
      const created: EditorSession = {
        transport: nextTransport,
        player: nextPlayer,
        // ⚠️ **取值器** → 读到的是**当前帧号**，而对象**身份不变**。
        get frame(): number {
          return frame;
        },
        fps: nextTransport.fps,
        frameCount,
        duration: nextTransport.duration,
        get playing(): boolean {
          return playing;
        },
        get camera(): CameraMode {
          return camera;
        },
        toggle(): void {
          transport?.toggle();
        },
        seek(timeSeconds: number): void {
          transport?.seek(timeSeconds, { snap: true });
        },
        setCamera(next: CameraMode): void {
          camera = next;
          player?.setView({ camera: next });
        },
      };
      session = created;
      return created;
    },
    detach(): void {
      session = null;
      transport = null;
      player = null;
    },
    updateFrame(nextFrame: number): void {
      frame = nextFrame;
    },
    updatePlaying(nextPlaying: boolean): void {
      playing = nextPlaying;
    },
    updateCamera(nextCamera: CameraMode): void {
      camera = nextCamera;
    },
  };
}
