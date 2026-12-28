/**
 * **源视频面板**（实施计划 **T22** · 编辑台）。
 *
 * ⚠️ **代理视频**：来自 `GET /api/materials/{id}/proxy`（**流式**）
 *   → 作业目录被清理后 **404** → 面板如实说「源视频不可用」，**不假装有视频**。
 * ⚠️ **视频不驱动动画**：人偶的时间由**共享层的 Transport** 决定；
 *   这里只做「**跟随**」——漂移超过容差才纠正（每帧都 seek → 视频卡顿）。
 * ⚠️ **没有原生控件**（审计 **BO4 · P2**）：`<video controls>` 的**进度条是界面上的第二个时间源**
 *   → 人偶 / 时间轴 / 视频可以**同时显示不同时刻**、**且不报错**。
 *   → **播放 / 暂停只走 `transport`**（工具条上的按钮）· 源视频**只跟随 `t`**。
 * ⚠️ **拖动源视频进度条 = 另一个时间源** → **不提供**（属 **T23** 的时间轴拖拽）。
 */
import { useEffect, useRef, useState } from 'react';

import { materialProxyUrl } from '../api/client';
import { followSourceVideo } from '../editor/source-video-sync';
import type { EditorSession } from '../editor/use-editor-session';

interface Props {
  /** 素材 id。 */
  readonly materialId: string;
  /** 当前会话（**用来跟随同一个 `t`**）。 */
  readonly session: EditorSession | null;
}

/**
 * 源视频面板。
 *
 * @param props 组件属性
 * @returns 组件
 */
export function SourceVideoPane({ materialId, session }: Props) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [unavailable, setUnavailable] = useState(false);

  useEffect(() => {
    if (session === null) return;
    const transport = session.transport;
    // ⚠️ **跟随 `t`**：时间**只来自 transport**（**绝不**从 `video.currentTime` 取）。
    const follow = (): void => {
      const video = videoRef.current;
      if (video === null) return;
      followSourceVideo({ video, timeSeconds: transport.time, playing: transport.playing });
    };
    const unsubscribeChange = transport.on('change', follow);
    // ⚠️ **播放 / 暂停只听 transport**（原生控件已去掉 → 视频不会自己走）。
    const unsubscribePlay = transport.on('play', follow);
    const unsubscribePause = transport.on('pause', follow);
    return () => {
      unsubscribeChange();
      unsubscribePlay();
      unsubscribePause();
    };
  }, [session]);

  return (
    <section className="pane">
      <div className="pane__head">源视频（代理视频 · 留在作业目录）</div>
      {unavailable ? (
        <p className="pane__note">
          源视频不可用（作业产物可能已清理）—— **素材包仍然可用**（人偶与时间轴照常）。
        </p>
      ) : (
        <video
          className="pane__video"
          ref={videoRef}
          src={materialProxyUrl(materialId)}
          playsInline
          onError={() => setUnavailable(true)}
        />
      )}
    </section>
  );
}
