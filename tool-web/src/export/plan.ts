/**
 * **导出计划**（实施计划 **§11** · 阶段 ⑧）—— **纯函数**。
 *
 * ⚠️ **为什么单独一个模块**：导出这一格有**几件必须逐字对**的事
 * （帧循环的上界 · ffmpeg 的参数 · 双版本的分辨率与帧率）
 * → 它们**必须能单测**（本仓**没有**浏览器 MCP、**不新增依赖**）
 * → 所以抽成**纯函数**（页与驱动脚本**共用同一份**）。
 *
 * ⚠️ **红线**：
 * · **R7**：视频**无音频**（ffmpeg 参数里的 `-an`）；
 * · **R14**：**双版本** 16:9 + 9:16；
 * · **R15**：视频里**只烧画面**（标记 / 高亮 / 队形图**一律不烧**）；
 * · **§11.2**：**必须**走共享渲染器（**不许**另写一套离屏渲染）。
 */

/** **画面比例**（两个版本 · R14）。 */
export type ExportAspect = '16:9' | '9:16';

/** 一个版本的**画面尺寸与产物文件名**（契约写死 · 计划 §11.2）。 */
export interface ExportAspectSpec {
  /** 宽（像素）。 */
  readonly width: number;
  /** 高（像素）。 */
  readonly height: number;
  /** 产物文件名（落在 `staging/<material_id>/`）。 */
  readonly video: string;
}

/**
 * **双版本的尺寸与文件名**（**逐字**按计划 §11.2：16:9 → 1920×1080 · 9:16 → 1080×1920）。
 *
 * ⚠️ **不许**用视口尺寸推算（截图尺寸要和目标分辨率一致 · §11.7）。
 */
export const EXPORT_ASPECTS: Readonly<Record<ExportAspect, ExportAspectSpec>> = {
  '16:9': { width: 1920, height: 1080, video: 'landscape.mp4' },
  '9:16': { width: 1080, height: 1920, video: 'portrait.mp4' },
};

/** **全部版本**（顺序 = 导出顺序）。 */
export const EXPORT_ASPECT_ORDER: readonly ExportAspect[] = ['16:9', '9:16'];

/** **队形图**的文件名。 */
export const EXPORT_FORMATION_FILENAME = 'formation.png';

/** **封面**的文件名。 */
export const EXPORT_COVER_FILENAME = 'cover.jpg';

/**
 * **导出这一格产出哪些文件**（类别 → 文件名）。
 *
 * ⚠️ **这一份是产物清单**（`job_files` 登记与断点续跑判据都按它）
 * → 改这里 → 登记与判据**同时**变（不会分叉）。
 */
export const EXPORT_ARTIFACTS: readonly { readonly kind: string; readonly filename: string }[] = [
  { kind: 'landscape_video', filename: 'landscape.mp4' },
  { kind: 'portrait_video', filename: 'portrait.mp4' },
  { kind: 'formation', filename: EXPORT_FORMATION_FILENAME },
  { kind: 'cover', filename: EXPORT_COVER_FILENAME },
];

/**
 * **帧循环的帧号**（**上界开区间** · §11.2）。
 *
 * ⚠️ **为什么必须是开区间**：共 `frameCount` 帧 → **不多渲一帧**
 * （多渲一帧 = 视频末尾多一帧静止画面 · **不报错**）。
 * → 反例：`i <= frameCount` → 末尾多一帧。
 *
 * @param frameCount 帧数（`choreo.frame_count`）
 * @returns 帧号列表（`0 … frameCount-1`）
 */
export function frameIndices(frameCount: number): number[] {
  if (!Number.isInteger(frameCount) || frameCount <= 0) return [];
  return Array.from({ length: frameCount }, (_unused, index) => index);
}

/**
 * **某一帧的时刻**（**秒**）。
 *
 * ⚠️ **单位是秒**（`AGENTS.md` §8）→ `t = i / fps`（不是毫秒、不是帧号）。
 *
 * @param index 帧号
 * @param fps 帧率
 * @returns 时刻（秒）
 */
export function frameTime(index: number, fps: number): number {
  return index / fps;
}

/**
 * **ffmpeg 的参数**（**逐字**按计划 §11.2 + **审计 CC1 · P1** 的两条补丁）。
 *
 * ⚠️ **逐字对**：
 * `-y -nostdin -f rawvideo -pix_fmt rgba -s WxH -r <fps> -i - -c:v libx264 -pix_fmt yuv420p -an
 *  -color_primaries bt709 -color_trc bt709 -colorspace bt709 <输出>`
 *
 * ⚠️ **`-an`**（**无声** · R7）；⚠️ **bt709 显式指定**（浏览器 sRGB → ffmpeg 默认转换会偏色）；
 * ⚠️ **`-pix_fmt yuv420p`**（兼容手机浏览器 · §11.7）。
 *
 * ⚠️ **`-y`（审计 CC1 · P1 · 承重的一条）**：**对同一素材重导出**时输出文件**已存在**
 *   → ffmpeg **拒覆盖**（stderr 打印 `already exists. Exiting.`）**却报告退出码 0**
 *   → 旧产物冒充新产物（状态位说谎 · **不报错**）+ 驱动写 stdin 时**挂死**。
 *   → `-y` = **不许交互地覆盖**（重导出因此**真的会重导**）。
 * ⚠️ **`-nostdin`**：ffmpeg 的**键盘交互**会从 stdin 读字节 → 我们的 stdin 正在喂
 *   **原始像素** → 交互读会**偷走视频数据** → 加它把交互**彻底关掉**（实测：管道输入照常工作）。
 *
 * @param options 参数（输出路径 / 宽 / 高 / 帧率）
 * @returns argv 片段（**不含**可执行文件名）
 */
export function buildFfmpegArgs(options: {
  readonly output: string;
  readonly width: number;
  readonly height: number;
  readonly fps: number;
}): string[] {
  return [
    // ⚠️ **`-y`**（审计 CC1 · P1）：输出已存在时**覆盖**（不许静默拒写）。
    '-y',
    // ⚠️ **`-nostdin`**：关掉 ffmpeg 的键盘交互（它会从 stdin 偷字节）。
    '-nostdin',
    '-f',
    'rawvideo',
    '-pix_fmt',
    'rgba',
    '-s',
    `${options.width}x${options.height}`,
    '-r',
    String(options.fps),
    '-i',
    '-',
    '-c:v',
    'libx264',
    '-pix_fmt',
    'yuv420p',
    '-an',
    '-color_primaries',
    'bt709',
    '-color_trc',
    'bt709',
    '-colorspace',
    'bt709',
    options.output,
  ];
}