/**
 * **视觉基线的覆盖轴表** —— **单一真相源**（生成与比对都用它）。
 *
 * ⚠️ **为什么必须写死覆盖轴**（第三十七轮 · 审计 **AJ1 · P2**）：
 *   「只按两条要求建基线」→ 没有「层关掉」的对照图 → 「第 2 ~ 4 层另有像素级效果」**不可验**；
 *   没有 `top` 档 → AH7 刚改的机位**不在基线里**；档位 / 视口 / 镜像没写死 → 基线**不可复现**，
 *   还可能把**镜像图**收进基线（镜像图进基线 = 基线会把镜像当成「正常」）。
 *   → 覆盖轴**逐项写死**在这里，**并在 `后台工具实施计划.md` §4.7 有同一张表的规格出处**。
 *
 * ⚠️ **基线只收非镜像图**：镜像由**镜像守门 ①**单独守（视觉回归**发现不了镜像**）。
 *
 * ⚠️ **层的对照**：每张「单关一层」的图都带一个**参照项**（同参数、全开）
 *   → 门禁据此断言「关掉这一层**画面必须变**」（第 2 ~ 4 层）
 *   或「**画面必须不变**」（第 1 层画家序 —— AH2：WebGL 路径由**深度缓冲**接管 → 像素无差异）。
 */
import type { CameraMode } from '@material/material/player';
import type { DeviceTier } from '@material/material/core/model';

import type { HarnessCue, HarnessForm } from '../../src/harness/params.ts';

/** 覆盖轴表里的一条（即一张基线图）。 */
export interface AxisEntry {
  /** 唯一 id（= 文件名主干）。 */
  readonly id: string;
  /** fixture 名。 */
  readonly fixture: string;
  /** 帧号。 */
  readonly frame: number;
  /** 人偶形态。 */
  readonly form: HarnessForm;
  /** 机位。 */
  readonly camera: CameraMode;
  /** 设备档位。 */
  readonly tier: DeviceTier;
  /** 视口宽（像素）。 */
  readonly width: number;
  /** 视口高（像素）。 */
  readonly height: number;
  /** 生效的深度线索层。 */
  readonly cues: readonly HarnessCue[];
  /**
   * **层对照的参照项**（同参数、全开的那张图的 id）—— 只有「单关一层」的条目有。
   *
   * ⚠️ 它同时决定断言的**方向**：
   *   · 关掉的是第 2 ~ 4 层 → 画面**必须变**（差异占比 ≥ `MIN_VISIBLE_DIFF_RATIO`）；
   *   · 关掉的是第 1 层（画家序）→ 画面**必须不变**（AH2：像素层面无独立贡献）。
   */
  readonly referenceId?: string;
}

/** 基准组合：形态 `both` / 档位 `mid` / 视口 960 × 540。 */
const BASE = {
  form: 'both',
  tier: 'mid',
  width: 960,
  height: 540,
} as const satisfies Partial<AxisEntry>;

/** 四层全开。 */
const ALL_CUES: readonly HarnessCue[] = ['painter', 'stroke_width', 'brightness', 'back_dim'];

/**
 * 生成条目 id（= 文件名主干）。
 *
 * ⚠️ **命名规则**（与 §4.7 的覆盖轴表一一对应）：
 *   `<fixture>__<camera>__<form>__<tier>__<宽>x<高>__f<帧号>__<层开关>.png`
 *
 * @param entry 条目（除 id 外）
 * @returns 文件名主干
 */
function makeId(entry: Omit<AxisEntry, 'id'>): string {
  const cuesTag =
    entry.cues.length === ALL_CUES.length
      ? 'all'
      : `no-${ALL_CUES.filter((cue) => !entry.cues.includes(cue)).join('-')}`;
  return [
    entry.fixture,
    entry.camera,
    entry.form,
    entry.tier,
    `${entry.width}x${entry.height}`,
    `f${entry.frame}`,
    cuesTag,
  ].join('__');
}

/**
 * 造一条覆盖轴条目（自动补 id）。
 *
 * @param entry 条目内容
 * @returns 完整条目
 */
function axis(entry: Omit<AxisEntry, 'id'>): AxisEntry {
  return { ...entry, id: makeId(entry) };
}

/**
 * **覆盖轴表**（**全部**基线图）。
 *
 * ⚠️ **逐轴的覆盖面**：
 * · **fixture**：v1-minimal / v1-full / v1-no-formation / **v1-empty**（0 帧 → 空画面，仍有一张基线）；
 * · **关键帧**：首帧 / 中间帧 / 末帧（各 fixture 的帧数不同 → 取各自的 0 / 中 / 末；
 *   ⚠️ **中间帧取「画面确实不同」的那一帧**：摆臂周期 60 帧 → 第 30 帧与首帧**逐像素相同**
 *   → 取第 15 帧（摆幅最大）。v1-minimal 的 3 帧**逐像素相同**（假人偶不动）→ 如实记录）；
 * · **形态**：`both`（基准）+ `silhouette` + `skeleton`（**必含 `both`** —— 否则线宽层不可证伪；
 *   ⚠️ **`both` 与 `silhouette` 的画面必须不同**（第三十八轮 · 审计 **AK1 · P2**）：口径 =
 *   `实施方案.md` §4.7「`both` 的唯一视觉口径」（剪影**半透明** + 细骨**不透明** → 细骨透得出来）→
 *   门禁 ① 的**「形态互异性」断言**守这一条；
 *   ⚠️ 「层效果」的对照图仍用 **`skeleton`** 形态（线宽层只作用在线段骨架上，审计 AH5））；
 * · **机位**：六档全覆盖（含 `top` —— AH7 刚改过）；
 * · **deviceTier**：low / mid / high（线宽是**绝对 px**，档位不同线宽不同）；
 * · **视口**：960 × 540（16:9）/ 540 × 960（9:16）/ 720 × 720（1:1）；
 * · **层开关**：四层各「单关一层」四张对照图（**第 2 ~ 4 层必须变、第 1 层必须不变**）；
 * · **镜像**：**基线一律不含镜像图**（镜像由镜像守门 ① 单独守）。
 */
export const AXES: readonly AxisEntry[] = [
  // ── ① fixture × 关键帧（首 / 中 / 末）× front 机位 ──────────────────────────
  axis({ fixture: 'v1-minimal', frame: 0, camera: 'front', cues: ALL_CUES, ...BASE }),
  axis({ fixture: 'v1-minimal', frame: 1, camera: 'front', cues: ALL_CUES, ...BASE }),
  axis({ fixture: 'v1-minimal', frame: 2, camera: 'front', cues: ALL_CUES, ...BASE }),
  axis({ fixture: 'v1-no-formation', frame: 0, camera: 'front', cues: ALL_CUES, ...BASE }),
  axis({ fixture: 'v1-no-formation', frame: 15, camera: 'front', cues: ALL_CUES, ...BASE }),
  axis({ fixture: 'v1-no-formation', frame: 59, camera: 'front', cues: ALL_CUES, ...BASE }),
  axis({ fixture: 'v1-full', frame: 0, camera: 'front', cues: ALL_CUES, ...BASE }),
  axis({ fixture: 'v1-full', frame: 15, camera: 'front', cues: ALL_CUES, ...BASE }),
  axis({ fixture: 'v1-full', frame: 119, camera: 'front', cues: ALL_CUES, ...BASE }),
  // ⚠️ **v1-empty 有 0 帧**：它的「首 / 中 / 末」是同一帧（第 0 帧）→ 只收一张「空画面」基线。
  axis({ fixture: 'v1-empty', frame: 0, camera: 'front', cues: ALL_CUES, ...BASE }),

  // ── ② 机位（六档全覆盖；front 已在 ①）────────────────────────────────────
  axis({ fixture: 'v1-minimal', frame: 0, camera: 'back', cues: ALL_CUES, ...BASE }),
  axis({ fixture: 'v1-minimal', frame: 0, camera: 'side', cues: ALL_CUES, ...BASE }),
  axis({ fixture: 'v1-minimal', frame: 0, camera: 'top', cues: ALL_CUES, ...BASE }),
  axis({ fixture: 'v1-minimal', frame: 0, camera: 'free', cues: ALL_CUES, ...BASE }),
  axis({ fixture: 'v1-minimal', frame: 0, camera: 'follow', cues: ALL_CUES, ...BASE }),

  // ── ③ 形态（both 已在 ①）─────────────────────────────────────────────────
  axis({
    fixture: 'v1-minimal',
    frame: 0,
    camera: 'front',
    cues: ALL_CUES,
    ...BASE,
    form: 'silhouette',
  }),
  axis({
    fixture: 'v1-minimal',
    frame: 0,
    camera: 'front',
    cues: ALL_CUES,
    ...BASE,
    form: 'skeleton',
  }),
  // ⚠️ **第二组「同参数 × 三形态」**（第三十八轮 · 审计 **AK1 · P2**）：门禁 ① 的
  //   **「形态互异性」断言**需要**不止一个**证人，且证人不能只落在「假人偶单人」上
  //   → 这里用 `v1-full`（**多成员**场景）补一组。
  axis({
    fixture: 'v1-full',
    frame: 15,
    camera: 'front',
    cues: ALL_CUES,
    ...BASE,
    form: 'silhouette',
  }),
  axis({
    fixture: 'v1-full',
    frame: 15,
    camera: 'front',
    cues: ALL_CUES,
    ...BASE,
    form: 'skeleton',
  }),

  // ── ④ 设备档位（mid 已在 ①）──────────────────────────────────────────────
  axis({
    fixture: 'v1-minimal',
    frame: 0,
    camera: 'front',
    cues: ALL_CUES,
    ...BASE,
    tier: 'low',
  }),
  axis({
    fixture: 'v1-minimal',
    frame: 0,
    camera: 'front',
    cues: ALL_CUES,
    ...BASE,
    tier: 'high',
  }),

  // ── ⑤ 视口比例（16:9 已在 ①）─────────────────────────────────────────────
  axis({
    fixture: 'v1-minimal',
    frame: 0,
    camera: 'front',
    cues: ALL_CUES,
    ...BASE,
    width: 540,
    height: 960,
  }),
  axis({
    fixture: 'v1-minimal',
    frame: 0,
    camera: 'front',
    cues: ALL_CUES,
    ...BASE,
    width: 720,
    height: 720,
  }),

  // ── ⑥ 深度线索的层对照（关一层 → 一张对照图）─────────────────────────────
  //    ⚠️ **用 `skeleton` 形态**：WebGL 路径里 `both` 的线段骨架被剪影粗骨**完全盖住**
  //      → 在 `both` 下关掉线宽层，画面**一个像素都不变**（层效果不可证伪）。
  //      `skeleton` 形态下线段骨架**露在外面** → 线宽层才有像素级效果（审计 AH5）。
  //    参照项 = 下面这张「skeleton · 全开」。
  axis({
    fixture: 'v1-no-formation',
    frame: 15,
    camera: 'front',
    cues: ALL_CUES,
    ...BASE,
    form: 'skeleton',
  }),
  ...(['painter', 'stroke_width', 'brightness', 'back_dim'] as const).map((cue) =>
    axis({
      fixture: 'v1-no-formation',
      frame: 15,
      camera: 'front',
      cues: ALL_CUES.filter((item) => item !== cue),
      ...BASE,
      form: 'skeleton',
      referenceId: 'v1-no-formation__front__skeleton__mid__960x540__f15__all',
    }),
  ),
];

/**
 * **层效果的断言方向**（哪一层关掉后画面**必须变**）。
 *
 * ⚠️ **第 1 层（画家序）不在其中** —— AH2 定稿：WebGL 路径由**深度缓冲**接管
 *   → 关掉画家序**像素画面不变**（基线**证伪不了**这一层 → 它的守门人是**渲染计划层**的断言）。
 *
 * @param cue 被关掉的那一层
 * @returns `'visible'`（必须变）/ `'none'`（必须不变）
 */
export function cueEffect(cue: HarnessCue): 'visible' | 'none' {
  return cue === 'painter' ? 'none' : 'visible';
}

/**
 * 按 id 找条目。
 *
 * @param id 条目 id
 * @returns 条目；找不到返回 `undefined`
 */
export function findAxis(id: string): AxisEntry | undefined {
  return AXES.find((entry) => entry.id === id);
}
