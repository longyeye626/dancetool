/**
 * **产品端（消费端）· 最小骨架**。
 *
 * ⚠️ **本项目当前只有「最小骨架」**：读包 → 共享渲染器 → 播放 → 8 拍显示。
 *   **还不是完整产品**（无素材库 / 无分享卡片 / 无反馈窗 / 无练习模式）。
 *
 * ⚠️ **读包走共享层的 `readMaterial`**（`@material/material/core/model`）——
 *   **不许**在产品端另写一份解析器（`AGENTS.md` §3 唯一真相源 · §3.4 规则 8）。
 * ⚠️ **出画走共享渲染器 `@material/player`**（R10：工具所见 = 用户所见）。
 * ⚠️ **时钟由宿主注入**：共享层不读时钟 → 这里用 rAF 的时间戳驱动
 *   `transport.tick(dt)` → `player.renderAt(t)`（`AGENTS.md` §4 / §9）。
 */
import { useCallback, useEffect, useMemo, useState } from 'react';
import type { ReactElement } from 'react';

import type { Material } from '@material/material/core/model';
import type { Player } from '@material/material/player';

import { EightCountStrip } from '../eight-count/EightCountStrip';
import { buildEightCountViews } from '../eight-count/eight-count';
import { loadMaterialPackage } from '../material/load';
import { createHostClock } from '../player/host-clock';
import { StagePlayer } from '../player/StagePlayer';

import { parseAppParams } from './params';

declare global {
  interface Window {
    /** 就绪信号（parity 的截图工具等它）。 */
    __renderReady?: boolean;
    /** 出错信号（截图工具读它 → 直接判红，而不是截一张空图）。 */
    __renderError?: string;
  }
}

/**
 * 产品端应用。
 *
 * @returns 元素
 */
export function App(): ReactElement {
  const params = useMemo(() => parseAppParams(window.location.search), []);
  const [material, setMaterial] = useState<Material | null>(null);
  const [player, setPlayer] = useState<Player | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [time, setTime] = useState(0);
  const [playing, setPlaying] = useState(false);

  // ⚠️ **parity 模式**：只出画、不出界面（门禁 ② 的比对入口）。
  useEffect(() => {
    if (!params.parity) return undefined;
    document.body.classList.add('parity');
    return () => {
      document.body.classList.remove('parity');
    };
  }, [params.parity]);

  // ① 读包（宿主侧 fetch → 共享层的 readMaterial）。
  useEffect(() => {
    let cancelled = false;
    void loadMaterialPackage(params.base, params.material)
      .then((loaded) => {
        if (cancelled) return;
        setMaterial(loaded);
      })
      .catch((reason: unknown) => {
        if (cancelled) return;
        const message = String(reason);
        setError(message);
        if (params.parity) {
          window.__renderError = message;
          document.body.dataset.renderError = '1';
        }
      });
    return () => {
      cancelled = true;
    };
  }, [params.base, params.material, params.parity]);

  // ② 宿主时钟：rAF 时间戳 → `transport.tick(dt)` → `renderAt(t)`。
  useEffect(() => {
    if (player === null) return undefined;
    const clock = createHostClock((dtSeconds) => {
      player.transport.tick(dtSeconds);
      player.renderAt(player.transport.time);
    });
    const offPlay = player.transport.on('play', () => {
      setPlaying(true);
      clock.start();
    });
    const offPause = player.transport.on('pause', () => {
      setPlaying(false);
      clock.stop();
    });
    const offChange = player.transport.on('change', () => {
      setTime(player.transport.time);
    });
    setTime(player.transport.time);
    setPlaying(player.transport.playing);
    return () => {
      offPlay();
      offPause();
      offChange();
      clock.stop();
    };
  }, [player]);

  const handleReady = useCallback(
    (ready: Player): void => {
      setPlayer(ready);
      if (!params.parity) return;
      // ⚠️ **就绪信号**：StagePlayer 内部已等过两帧 rAF → 这里再补一帧，确保上屏。
      window.requestAnimationFrame(() => {
        window.__renderReady = true;
        document.body.dataset.renderReady = '1';
      });
    },
    [params.parity],
  );

  const handleError = useCallback(
    (reason: unknown): void => {
      const message = String(reason);
      setError(message);
      if (!params.parity) return;
      window.__renderError = message;
      document.body.dataset.renderError = '1';
    },
    [params.parity],
  );

  // ③ 8 拍组（**由包的 beats 块派生** —— 不另算节拍）。
  const eightCounts = useMemo(
    () => (material === null ? [] : buildEightCountViews(material.beats, time)),
    [material, time],
  );

  const frameCount = material?.choreo.frame_count ?? 0;
  const currentFrame = player?.transport.frame ?? 0;

  /** 播放 / 暂停（**唯一入口** = transport）。 */
  const togglePlayback = useCallback((): void => {
    if (player === null) return;
    player.transport.toggle();
    player.renderAt(player.transport.time);
  }, [player]);

  /** 逐帧步进（正数向前、负数向后）。 */
  const stepFrame = useCallback(
    (frames: number): void => {
      if (player === null) return;
      player.transport.step(frames);
      player.renderAt(player.transport.time);
    },
    [player],
  );

  /** 定位到某一帧。 */
  const seekFrame = useCallback(
    (frame: number): void => {
      if (player === null) return;
      player.transport.seek(frame / player.transport.fps);
      player.renderAt(player.transport.time);
    },
    [player],
  );

  if (params.parity) {
    return (
      <div className="app app-parity">
        {material === null ? null : (
          <StagePlayer
            material={material}
            form={params.form}
            camera={params.camera}
            tier={params.tier}
            cues={params.cues}
            mirror={params.mirror}
            size={{ width: params.width, height: params.height }}
            initialTime={params.frame / material.choreo.fps}
            onReady={handleReady}
            onError={handleError}
          />
        )}
      </div>
    );
  }

  return (
    <div className="app">
      <header className="app-header">
        <h1 className="app-title">{material?.song.title ?? material?.id ?? 'DanceTool'}</h1>
        <p className="app-subtitle">{material?.id ?? '读取素材包…'}</p>
      </header>

      {error !== null ? <p className="app-error">读不到素材包：{error}</p> : null}

      <main className="app-main">
        {material === null ? (
          <p className="app-loading">读取素材包…</p>
        ) : (
          <StagePlayer
            material={material}
            form={params.form}
            camera={params.camera}
            tier={params.tier}
            cues={params.cues}
            mirror={params.mirror}
            initialTime={params.frame / material.choreo.fps}
            onReady={handleReady}
            onError={handleError}
          />
        )}
      </main>

      <section className="panel">
        <h2 className="panel-title">8 拍</h2>
        <EightCountStrip views={eightCounts} />
      </section>

      <section className="panel panel-timeline">
        <h2 className="panel-title">时间轴</h2>
        <input
          className="scrub"
          type="range"
          min={0}
          max={Math.max(frameCount - 1, 0)}
          step={1}
          value={currentFrame}
          aria-label="播放头（帧）"
          onChange={(event) => {
            seekFrame(Number(event.target.value));
          }}
        />
        <div className="controls">
          <button type="button" className="btn" onClick={() => stepFrame(-1)}>
            ◀ 帧
          </button>
          <button type="button" className="btn btn-primary" onClick={togglePlayback}>
            {playing ? '暂停' : '播放'}
          </button>
          <button type="button" className="btn" onClick={() => stepFrame(1)}>
            帧 ▶
          </button>
        </div>
        <p className="time-readout">
          第 {currentFrame} / {Math.max(frameCount - 1, 0)} 帧 · {time.toFixed(2)} s
        </p>
      </section>
    </div>
  );
}
