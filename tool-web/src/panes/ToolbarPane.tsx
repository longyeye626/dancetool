/**
 * **工具条面板**（实施计划 **T22** · 编辑台）。
 *
 * ⚠️ **只读控制**：本棒**只做**播放 / 暂停 / 定位 / 改机位 / 读数；
 *   拖拽、快捷键、Undo 属 **T23**（不在本棒）。
 */
import { CAMERA_MODES, type CameraMode } from '@material/material/player';

import type { EditorSession } from '../editor/use-editor-session';
import { timeOfFrame } from '../editor/timeline-model';

/** **机位档位的中文标签**（界面显示用；档位本身来自共享层）。 */
const CAMERA_LABELS: Readonly<Record<CameraMode, string>> = {
  front: '正面',
  back: '背面',
  side: '侧面',
  top: '俯视',
  free: '前右上',
  follow: '跟随主体',
};

/**
 * 判断一个字符串是不是**合法机位档位**。
 *
 * @param value 待判的值
 * @returns 是合法档位时为 `true`
 */
function isCameraMode(value: string): value is CameraMode {
  return (CAMERA_MODES as readonly string[]).includes(value);
}

interface Props {
  /** 当前会话（**没就绪时是 `null`**）。 */
  readonly session: EditorSession | null;
  /** 素材 id（**显示用**）。 */
  readonly materialId: string;
  /** 回素材库。 */
  readonly onClose: () => void;
}

/**
 * 工具条。
 *
 * @param props 组件属性
 * @returns 组件
 */
export function ToolbarPane({ session, materialId, onClose }: Props) {
  return (
    <div className="toolbar">
      <button type="button" className="button" onClick={onClose}>
        ← 素材库
      </button>
      <span className="toolbar__id">{materialId}</span>
      {session === null ? (
        <span className="toolbar__hint">加载中…</span>
      ) : (
        <>
          {/* ⚠️ **播放 / 暂停的唯一入口**（审计 **BO4 · P2**）：源视频**没有原生控件**
              → 界面上的**第二个时间源**已消除 → 播放状态**只由 transport 决定**。 */}
          <button type="button" className="button" onClick={session.toggle}>
            {session.playing ? '暂停' : '播放'}
          </button>
          <button type="button" className="button" onClick={() => session.seek(0)}>
            回到起点
          </button>
          <span className="toolbar__readout">
            {timeOfFrame(session.frame, session.fps).toFixed(2)} 秒 · 第 {session.frame} 帧 /{' '}
            {session.frameCount} 帧（{session.fps} fps）
          </span>
          <label className="toolbar__camera">
            机位
            <select
              className="field__input"
              value={session.camera}
              onChange={(event) => {
                const next = event.target.value;
                if (isCameraMode(next)) session.setCamera(next);
              }}
            >
              {CAMERA_MODES.map((mode) => (
                <option key={mode} value={mode}>
                  {CAMERA_LABELS[mode]}
                </option>
              ))}
            </select>
          </label>
        </>
      )}
    </div>
  );
}
