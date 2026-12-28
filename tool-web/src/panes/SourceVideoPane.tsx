/**
 * **源视频面板**（实施计划 **T22** · 编辑台）。
 *
 * ⚠️ **代理视频**：来自 `GET /api/materials/{id}/proxy`（**流式**）
 *   → 作业目录被清理后 **404** → 面板如实说「源视频不可用」，**不假装有视频**。
 * ⚠️ **视频不驱动动画**：人偶的时间由**共享层的 Transport** 决定；
 *   这里只做「**跟随**」——漂移超过 0.3 秒才纠正（每帧都 seek → 视频卡顿）。
 */
import { useEffect, useRef, useState } from 'react';

import { materialProxyUrl } from '../api/client';
import type { EditorSession } from '../editor/use-editor-session';

/** 视频与 `t` 的**最大容许漂移**（秒）—— 超过它才纠正。 */
const SYNC_TOLERANCE_SECONDS = 0.3;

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
    const unsubscribe = session.transport.on('change', () => {
      const video = videoRef.current;
      if (video === null) return;
      const target = session.transport.time;
      if (Math.abs(video.currentTime - target) > SYNC_TOLERANCE_SECONDS) {
        video.currentTime = target;
      }
      if (session.transport.playing && video.paused) {
        void video.play();
      }
      if (!session.transport.playing && !video.paused) {
        video.pause();
      }
    });
    return unsubscribe;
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
          controls
          onError={() => setUnavailable(true)}
        />
      )}
    </section>
  );
}
