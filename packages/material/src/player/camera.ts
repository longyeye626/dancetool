/**
 * **相机档位** —— 六种机位的**摆位**（`实施方案.md` §4.5 的相机表 · T09 落地）。
 *
 * ⚠️ **`back` 是「世界坐标里的相机位」，不是「相对舞者」的位**（`实施方案.md` §4.5 的警告）：
 *   舞者面向 5 点（背对观众）时，用 `back` 档看到的**反而是正面**。
 *   → 它是**世界坐标**里的一个固定位置，与舞者的朝向无关。
 *
 * ⚠️ **`stage_rotation` 与相机档位是两件事**（`AGENTS.md` §3.1）：
 *   `stage_rotation` 在**转换阶段**就把**整帧**（每个关节 + root + facing）旋到舞台坐标；
 *   渲染器**不读**它 → 背面机位素材用 `front` 档渲染出来**就是正视图**。
 *   这是**事实**，不是 bug（`实施方案.md` §4.4 的「附带事实」）。
 *
 * ⚠️ **摆位是纯函数**：同一个 (档位, 素材, 帧, 构图) → 同一个机位；**不读时钟、不用随机数**。
 */
import type { FullTrackView, Material as MaterialPackage, Vec3 } from '@material/material/core/model';

/** 相机档位（**六种**）。 */
export type CameraMode = 'front' | 'back' | 'side' | 'top' | 'free' | 'follow';

/** 全部相机档位（**顺序即表格顺序**）。 */
export const CAMERA_MODES: readonly CameraMode[] = ['front', 'back', 'side', 'top', 'free', 'follow'];

/** 相机的垂直视场角（度）—— **场景与摆位共用这一个值**（否则两处各算一份会漂）。 */
export const CAMERA_FOV_DEG = 50;

/**
 * **一个机位**（世界坐标，米）。
 */
export interface CameraPose {
  /** 档位。 */
  readonly mode: CameraMode;
  /** 相机位置（世界坐标，米）。 */
  readonly position: Vec3;
  /** 注视点（世界坐标，米）。 */
  readonly target: Vec3;
  /** 相机上方向（世界坐标；`top` 档用 `(0, 0, -1)` → **+Z 画在图的下方**）。 */
  readonly up: Vec3;
}

/** 归一化后的身高（米）—— `实施方案.md` §4.7：统一归一化到 **1.70 m**。 */
const FIGURE_HEIGHT_M = 1.7;

/** 水平机位的注视高度（米）—— 人偶躯干高度。 */
const CAMERA_TARGET_HEIGHT_M = 0.9;

/** 俯视机位的相机高度（米）—— 俯视看**队形**，不按人偶高度算距离。 */
const TOP_CAMERA_HEIGHT_M = 6;

/** 各档位的**方向**（单位向量；从注视点指向相机）。 */
const MODE_DIRECTIONS: Record<CameraMode, Vec3> = {
  front: { x: 0, y: 0.05, z: 1 },
  back: { x: 0, y: 0.05, z: -1 },
  side: { x: 1, y: 0.05, z: 0 },
  top: { x: 0, y: 1, z: 0 },
  free: { x: 0.62, y: 0.42, z: 0.62 },
  follow: { x: 0, y: 0.05, z: 1 },
};

/**
 * **主体成员** —— `follow` 档跟随谁（**确定性**：从素材决定，**不得**用随机或时钟）。
 *
 * ⚠️ **口径**：`choreo.tracks` 里**第一条 full 轨**的成员。
 *   （full 轨才有 3D 人偶；root 轨成员只存走位与朝向 → 跟随它们没有意义。）
 *   → 没有 full 轨时（空包 / 纯 root 轨包）→ `undefined` → `follow` 退化为舞台中心机位。
 *
 * @param material 运行时素材包
 * @returns 主体成员的 full 轨（没有则是 `undefined`）
 */
export function resolvePrimaryTrack(material: MaterialPackage): FullTrackView | undefined {
  for (const track of material.tracks) {
    if (track.kind === 'full') return track;
  }
  return undefined;
}

/**
 * 相机到注视点的距离（米）—— **由构图参数决定**（`figureHeightRatio`）。
 *
 * ⚠️ **为什么距离跟着构图走**：`figureHeightRatio` = 「人偶高度占画面**高度**的比例」
 *   （`实施方案.md` §4.6 的构图表）→ 相机退远一点，人偶就矮一点 → **构图是视口的纯函数**
 *   （审计 AD5 · P2）。
 *
 * @param ratio 人偶高度占画面高度的比例
 * @returns 距离（米）
 */
export function framedDistanceM(ratio: number): number {
  const safe = ratio > 0 ? ratio : 0.85;
  const fovY = (CAMERA_FOV_DEG * Math.PI) / 180;
  return FIGURE_HEIGHT_M / (2 * safe * Math.tan(fovY / 2));
}

/**
 * 解析某个机位。
 *
 * ⚠️ **`follow` 的跟随对象是主体成员**（`resolvePrimaryTrack`）：
 *   相机**位置**与**注视点**都跟着主体的走位（root）平移 → 主体始终在画面中央。
 *
 * @param mode 相机档位
 * @param material 运行时素材包（用来定主体成员）
 * @param frame 当前**全局**帧号（`follow` 要读主体的走位）
 * @param figureHeightRatio 人偶高度占画面高度的比例（构图参数；缺省 = 16:9 的 0.85）
 * @returns 机位
 */
export function resolveCameraPose(
  mode: CameraMode,
  material: MaterialPackage,
  frame: number,
  figureHeightRatio?: number,
): CameraPose {
  const stageTarget: Vec3 = { x: 0, y: CAMERA_TARGET_HEIGHT_M, z: 0 };
  const distance = framedDistanceM(figureHeightRatio ?? 0.85);

  let target = stageTarget;
  let direction = MODE_DIRECTIONS[mode];

  if (mode === 'follow') {
    const primary = resolvePrimaryTrack(material);
    const inTrack =
      primary !== undefined &&
      frame >= primary.startIndex &&
      frame < primary.startIndex + primary.frameCount;
    if (primary !== undefined && inTrack) {
      const root = primary.getRoot(frame);
      target = { x: root.x, y: CAMERA_TARGET_HEIGHT_M, z: root.z };
    }
    // 主体还没入场 / 没有 full 轨 → 退回舞台中心（**不抛错**：空包也要能出画）。
  }

  const length = Math.hypot(direction.x, direction.y, direction.z);
  const unit: Vec3 =
    length > 1e-9
      ? { x: direction.x / length, y: direction.y / length, z: direction.z / length }
      : { x: 0, y: 0, z: 1 };
  const span = mode === 'top' ? TOP_CAMERA_HEIGHT_M : distance;

  return {
    mode,
    position: {
      x: target.x + unit.x * span,
      y: target.y + unit.y * span,
      z: target.z + unit.z * span,
    },
    target,
    up: mode === 'top' ? { x: 0, y: 0, z: -1 } : { x: 0, y: 1, z: 0 },
  };
}
