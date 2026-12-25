/**
 * fixture 确定性生成器（T07）—— 造 4 个 fixture（右手系）+「正对镜头的假人偶」测试数据。
 *
 * ⚠️ **确定性**（`packages/material/fixtures/README.md` §5.4 / `AGENTS.md` §4）：
 *   · **禁止 `Math.random`** —— 本文件里的伪随机**只有 LCG**（线性同余、固定种子）；
 *   · 同一命令跑两次 → **逐字节一致**（`pnpm -F @material/material fixtures` 连跑两次 `git diff` 必须为空）；
 *   · **不用 `Math.sin` / `Math.cos`** —— 它们的末位在不同 JS 引擎上可能差 1 ulp
 *     → 同一份生成器在两台机器上可能产出**差几个字节**的二进制 → CI 的 diff 门禁反复变红。
 *     本文件用**只含四则运算**的泰勒级数实现 `dsin` / `dcos`（见下）→ **逐平台逐位一致**。
 *
 * ⚠️ **不引入 ajv**（审计 X6 / Y2 的依赖口径）：本生成器只 import `@material/core` 里**无 ajv** 的模块
 *   （`core/stride.ts` 的常量 + `core/material.types.ts` 的**类型**）
 *   → **校验放在测试里**（`packages/material/test/fixtures.test.ts` 走带 ajv 的 `parseMaterial`）。
 *
 * ⚠️ **帧内偏移的唯一真相源 = `packages/material/src/core/stride.ts`**（`AGENTS.md` §3.3）
 *   —— 本文件**不硬编码** 77 / 3 / 19 / 57 / 76 这类数字。
 *
 * ⚠️ **右手系**（`AGENTS.md` §3.1）：`+X` = 角色**左手**方向 / `+Y` = 上 / `+Z` = 角色正前方。
 *   `l_*` 关节在 +X 侧、`r_*` 在 -X 侧；`l_shoulder` / `r_shoulder` **严格关于 YZ 平面对称**
 *   （同 y 同 z）→ `facing = 0` 时不变式 ⑧ 成立。
 *
 * ⚠️ **不变式 ⑧**（`normalize(cross(l_shoulder − r_shoulder, up)) == (sin(facing), 0, cos(facing))`）：
 *   本生成器只在 `facing` 取**扇区中心**（0 / ±45° / ±90° / ±135° / 180°）时写姿态 ——
 *   扇区**边界**角经 float32 落盘后量化误差会让 4/8 的边界翻到相邻扇区（审计 AA1）
 *   → 标签差 45° 且**不报错** → 绝不能把边界角冻进基线。
 *
 * ⚠️ **接地**：参考姿态的**脚趾** y = 0.00（脚踝在 0.10）—— 接地参考点是**脚趾**，不是踝；
 *   本生成器**不抬高**脚（脚着地假设）→ 每帧的最低脚恒在 y = 0。
 */
import { mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

import {
  CONF_OFFSET,
  FACING_OFFSET,
  FLOAT32_BYTES,
  FULL_STRIDE,
  JOINT_COUNT,
  ROOT_FACING_OFFSET,
  ROOT_STRIDE,
  XYZ_STRIDE,
  strideOf,
} from '../src/core/stride.ts';
import type { Skeleton } from '../src/core/material.types.ts';

/* -------------------------------------------------------------------------- */
/* 常量                                                                        */
/* -------------------------------------------------------------------------- */

/**
 * 生成器版本（写进 `fixture-meta.json` 的 `generator` 字段 —— 算法变更时递增）。
 *
 * ⚠️ **@2（审计 AB5）**：髋高由**写死的常量**改成**由姿态推导**（`AGENTS.md` §3.1 的
 *   `hip_height(t)` 口径）→ 生成器的算法变了 → 版本**必须**递增。
 *   （本版的 `.bin` **逐字节不变** —— 推导出的髋高恰好等于旧写死值；
 *   这本身是证据：**产出对「参考姿态怎么表达」不敏感**。）
 */
const GENERATOR_VERSION = 2;

/** `fixture-meta.json` 的 `generator` 字段值。 */
const GENERATOR_NAME = `make-fixtures.ts@${GENERATOR_VERSION}`;

/** 本文件所在的 fixtures 目录。 */
const FIXTURES_DIR = dirname(fileURLToPath(import.meta.url));

/** 全部 fixture 的帧率（秒⁻¹）。 */
const FPS = 30;

/**
 * 归一化后的 `scale`（**整段常量** —— `AGENTS.md` §9「逐帧缩放会伪装成人在长高 / 变矮」）。
 *
 * ⚠️ **导出**：单测直接比对它（**不**「测试与实现各算一次」—— 审计 F4）。
 */
export const SCALE = 1.0;

/**
 * 头顶补偿（米）—— 鼻尖 landmark 到头顶的距离（`AGENTS.md` §9）。
 *
 * ⚠️ **导出**：单测用它核对「头顶高 = 头关节 y + 0.15 = 1.70 m」（身高归一化口径）。
 */
export const HEAD_TOP_COMPENSATION = 0.15;

/** 摆臂幅度（弧度）—— 约 17°。 */
const ARM_SWING_AMPLITUDE = 0.3;

/** 摆臂周期（帧）—— 60 帧 = 2 s（fps = 30）。 */
const ARM_SWING_PERIOD_FRAMES = 60;

/** π（弧度）。 */
const PI = Math.PI;

/** 2π（弧度）。 */
const TWO_PI = PI * 2;

/** LCG 的种子（固定 → 可复现）。 */
const LCG_SEED = 20261226;

/** LCG 的乘数（Numerical Recipes 的参数）。 */
const LCG_MULTIPLIER = 1664525;

/** LCG 的增量。 */
const LCG_INCREMENT = 1013904223;

/** LCG 的模（2³²）。 */
const LCG_MODULUS = 4294967296;

/* -------------------------------------------------------------------------- */
/* 骨架与参考姿态                                                              */
/* -------------------------------------------------------------------------- */

/** 关节名（19 个，顺序固定 —— R5）。 */
type JointName = Skeleton['joint_names'][number];

/** 三维坐标（元组，x / y / z）。 */
type Vec3Tuple = readonly [number, number, number];

/** 一帧的姿态（按关节名索引）。 */
export type Pose = { readonly [K in JointName]: Vec3Tuple };

/**
 * 骨架元信息（**必须进包**，不得硬编码在渲染器里 —— `AGENTS.md` §3.2）。
 *
 * ⚠️ `joint_names` / `joint_roles` / `joint_parents` 与 `实施方案.md` §3.2 的示例**逐字一致**
 *   —— 这里的类型是**生成物**（`core/material.types.ts`）→ 顺序错了编译期就红。
 */
const SKELETON: Skeleton = {
  format: 'bin_f32_v1',
  layout: 'xyz_conf_facing',
  joint_names: [
    'hips',
    'spine',
    'chest',
    'neck',
    'head',
    'l_shoulder',
    'l_elbow',
    'l_wrist',
    'r_shoulder',
    'r_elbow',
    'r_wrist',
    'l_hip',
    'l_knee',
    'l_ankle',
    'l_toe',
    'r_hip',
    'r_knee',
    'r_ankle',
    'r_toe',
  ],
  joint_roles: {
    hips: 'torso',
    spine: 'torso',
    chest: 'torso',
    neck: 'torso',
    head: 'head',
    l_shoulder: 'arm',
    l_elbow: 'arm',
    l_wrist: 'hand',
    r_shoulder: 'arm',
    r_elbow: 'arm',
    r_wrist: 'hand',
    l_hip: 'leg',
    l_knee: 'leg',
    l_ankle: 'leg',
    l_toe: 'foot',
    r_hip: 'leg',
    r_knee: 'leg',
    r_ankle: 'leg',
    r_toe: 'foot',
  },
  joint_parents: {
    hips: null,
    spine: 'hips',
    chest: 'spine',
    neck: 'chest',
    head: 'neck',
    l_shoulder: 'chest',
    l_elbow: 'l_shoulder',
    l_wrist: 'l_elbow',
    r_shoulder: 'chest',
    r_elbow: 'r_shoulder',
    r_wrist: 'r_elbow',
    l_hip: 'hips',
    l_knee: 'l_hip',
    l_ankle: 'l_knee',
    l_toe: 'l_ankle',
    r_hip: 'hips',
    r_knee: 'r_hip',
    r_ankle: 'r_knee',
    r_toe: 'r_ankle',
  },
};

/**
 * 参考姿态（`packages/material/fixtures/README.md` §4.1）—— 右手系、`scale = 1.0`、身高 1.70 m。
 *
 * ⚠️ **局部坐标：髋部在原点**（`hips` = `[0, 0, 0]`）—— **绝对高度由脚推导**
 *   （`deriveHipHeight` → `AGENTS.md` §3.1 的 `hip_height(t)` 口径）。
 *   → 写死 `hips.y = 0.95` 是**与红线相反的示范**（审计 AB5）：个体比例一变就
 *     「脚陷地下 / 整体浮空 5~12 cm」，且**不报错**（`AGENTS.md` §9 的陷阱清单）。
 *   → 本表只描述**身体的相对几何**；接地由生成器**推导**。
 * ⚠️ **`l_shoulder` / `r_shoulder` 严格关于 YZ 平面对称**（同 y = 0.43、同 z = 0.00）
 *   → `cross(l_shoulder − r_shoulder, up) = (0, 0, 0.36)` → 归一化 `(0, 0, 1)` = `(sin 0, 0, cos 0)`
 *   → 不变式 ⑧ 在 `facing = 0` 时成立（否则**不报错**，只是渲染出来的人偶与箭头对不上）。
 * ⚠️ **最低脚 = 脚趾（局部 y = −0.95）**，脚踝在 −0.85 —— 接地参考点是**脚趾**，不是踝。
 */
export const REFERENCE_POSE: Pose = {
  hips: [0.0, 0.0, 0.0],
  spine: [0.0, 0.15, 0.01],
  chest: [0.0, 0.29, 0.0],
  neck: [0.0, 0.45, -0.01],
  head: [0.0, 0.6, 0.0],
  l_shoulder: [0.18, 0.43, 0.0],
  l_elbow: [0.22, 0.17, 0.02],
  l_wrist: [0.2, -0.07, 0.05],
  r_shoulder: [-0.18, 0.43, 0.0],
  r_elbow: [-0.22, 0.17, 0.02],
  r_wrist: [-0.2, -0.07, 0.05],
  l_hip: [0.1, -0.05, 0.0],
  l_knee: [0.11, -0.45, 0.01],
  l_ankle: [0.11, -0.85, 0.0],
  l_toe: [0.11, -0.95, 0.12],
  r_hip: [-0.1, -0.05, 0.0],
  r_knee: [-0.11, -0.45, 0.01],
  r_ankle: [-0.11, -0.85, 0.0],
  r_toe: [-0.11, -0.95, 0.12],
};

/**
 * 髋高（**推导值**）—— `AGENTS.md` §3.1：`hip_height(t)` = −min(local_y(l_ankle, r_ankle, l_toe, r_toe))。
 *
 * ⚠️ **不是写死的常量**（审计 AB5 · P3）：`hip_height` 是**推导值**；
 *   写死它 → 个体比例一变就「脚陷地下 / 整体浮空 5~12 cm」，且**不报错**。
 * ⚠️ **接地参考点是脚趾**（不是踝）—— 与 `AGENTS.md` §9 的「同一个脚参考点」口径一致。
 *
 * @param pose 局部姿态
 * @returns 髋高（米，**非负**）
 */
export function deriveHipHeight(pose: Pose): number {
  const lowest = Math.min(pose.l_ankle[1], pose.r_ankle[1], pose.l_toe[1], pose.r_toe[1]);
  return -lowest;
}

/**
 * 把姿态整体抬高（**只改 y**）—— 接地用。
 *
 * @param pose 局部姿态
 * @param height 抬高量（米）
 * @returns 抬高后的姿态
 */
function liftPose(pose: Pose, height: number): Pose {
  const result = {} as { [K in JointName]: Vec3Tuple };
  for (const name of Object.keys(pose) as JointName[]) {
    const point = pose[name];
    result[name] = [point[0], point[1] + height, point[2]];
  }
  return result;
}

/**
 * 每个关节的置信度（**整段常量**）—— 由 LCG 逐关节生成。
 *
 * ⚠️ **取值范围 [0.93, 1.0]**：保持高位 → 渲染端**不触发低置信度降级**
 *   （fixture 的任务是**格式契约**，不是「长什么样」；降级路径另有样本）。
 */
const CONFIDENCES: Record<JointName, number> = buildConfidences();

/* -------------------------------------------------------------------------- */
/* 确定性原语                                                                  */
/* -------------------------------------------------------------------------- */

/**
 * **确定性正弦**（泰勒级数 + 区间归约）—— 刻意**不用** `Math.sin`。
 *
 * ⚠️ **为什么不用 `Math.sin`**：IEEE-754 只规定了 `sin` 的**正确舍入**，
 *   各 JS 引擎的实际实现并不一致（末位可能差 1 ulp）→ 同一份生成器在两台机器上
 *   可能产出**差几个字节**的二进制 → CI 的 diff 门禁会**反复变红**。
 *   → 这里用**只含四则运算**的泰勒级数 → **逐平台逐位一致**。
 *
 * ⚠️ **精度**：在 `[-π/2, π/2]` 上取到 `x²¹` 项 → **截断 < 1e-18**（泰勒级数在这个区间上的截断项）。
 *   ⚠️ **但实测的最大绝对误差 ≈ 2.5e-15**（`dsin` ≈ 7.8e-16；200 万点稠密网格、`[-20, 20]`）——
 *   **主导项是「舍入」不是「截断」**（`dcos(x) = dsin(x + π/2)` 在大 x 上先丢一位）。
 *   （口径更正自审计 **AB2**：原文写的「截断误差 < 1e-15」把**舍入**误记成了**截断**。）
 *
 * @param x 角度（**弧度**）
 * @returns 正弦值（≈ `Math.sin(x)`）
 */
export function dsin(x: number): number {
  // ① 归约到 `[-π, π)`。
  let a = x - TWO_PI * Math.floor((x + PI) / TWO_PI);
  // ② 折叠到 `[-π/2, π/2]`：`sin(π − a) = sin(a)`、`sin(−π − a) = sin(a)`。
  if (a > PI / 2) a = PI - a;
  else if (a < -PI / 2) a = -PI - a;
  // ③ 泰勒级数（Horner 形式，`u = a²`）。
  const u = a * a;
  const p =
    1 +
    u *
      (-1 / 6 +
        u *
          (1 / 120 +
            u *
              (-1 / 5040 +
                u *
                  (1 / 362880 +
                    u *
                      (-1 / 39916800 +
                        u *
                          (1 / 6227020800 +
                            u *
                              (-1 / 1307674368000 +
                                u *
                                  (1 / 355687428096000 +
                                    u *
                                      (-1 / 121645100408832000 +
                                        u * (1 / 51090942171709440000))))))))));
  return a * p;
}

/**
 * **确定性余弦**（= `dsin(x + π/2)`）。
 *
 * @param x 角度（**弧度**）
 * @returns 余弦值（≈ `Math.cos(x)`）
 */
export function dcos(x: number): number {
  return dsin(x + PI / 2);
}

/**
 * 量化到 1e-4（米）。
 *
 * ⚠️ **为什么量化**：把「双精度的末位噪声」在落盘前抹掉 → 写进 `.bin` 的值干净可读，
 *   且跨平台的末位差异不可能跨过量化边界 → **字节稳定**。
 *
 * @param value 原始值（米）
 * @returns 量化后的值（米）
 */
function quantize(value: number): number {
  return Math.round(value * 10000) / 10000;
}

/**
 * 逐关节的置信度（LCG 生成，**固定种子 + 固定遍历顺序** → 可复现）。
 *
 * @returns 19 个关节的置信度（0 ~ 1）
 */
function buildConfidences(): Record<JointName, number> {
  let state = LCG_SEED;
  const next = (): number => {
    // ⚠️ 乘积 < 2⁵³ → 双精度**精确** → 取模结果逐平台一致。
    state = (state * LCG_MULTIPLIER + LCG_INCREMENT) % LCG_MODULUS;
    return state / LCG_MODULUS;
  };
  // ⚠️ **求值顺序 = 源码顺序**（对象字面量的属性按书写顺序求值）→ 逐关节取值可复现。
  return {
    hips: confidence(next),
    spine: confidence(next),
    chest: confidence(next),
    neck: confidence(next),
    head: confidence(next),
    l_shoulder: confidence(next),
    l_elbow: confidence(next),
    l_wrist: confidence(next),
    r_shoulder: confidence(next),
    r_elbow: confidence(next),
    r_wrist: confidence(next),
    l_hip: confidence(next),
    l_knee: confidence(next),
    l_ankle: confidence(next),
    l_toe: confidence(next),
    r_hip: confidence(next),
    r_knee: confidence(next),
    r_ankle: confidence(next),
    r_toe: confidence(next),
  };
}

/**
 * 把一个 LCG 输出映射到置信度区间。
 *
 * @param next LCG 取值函数
 * @returns 置信度（0.93 ~ 1.0）
 */
function confidence(next: () => number): number {
  return quantize(0.93 + 0.07 * next());
}

/* -------------------------------------------------------------------------- */
/* 姿态变换                                                                    */
/* -------------------------------------------------------------------------- */

/**
 * 水平平移（**只改水平分量** —— 接地由 Y 负责，根位移不改高度）。
 *
 * @param point 原点
 * @param dx X 位移（米）
 * @param dz Z 位移（米）
 * @returns 平移后的点
 */
function translate(point: Vec3Tuple, dx: number, dz: number): Vec3Tuple {
  return [point[0] + dx, point[1], point[2] + dz];
}

/**
 * 绕 **X 轴**旋转一个点（矢状面内的摆动）。
 *
 * ⚠️ **为什么绕 X 轴**：X = 角色左手方向 → 绕 X 轴 = **矢状面**内的前后摆动
 *   → `x` 分量**不变** → 左右镜像对称性保持 ✓（不变式 ⑧ 只看肩向量，而肩不动）。
 *
 * @param point 待旋转的点
 * @param pivot 旋转中心
 * @param angle 旋转角（**弧度**，绕 X 轴）
 * @returns 旋转后的点
 */
function rotateSagittal(point: Vec3Tuple, pivot: Vec3Tuple, angle: number): Vec3Tuple {
  const cos = dcos(angle);
  const sin = dsin(angle);
  const dy = point[1] - pivot[1];
  const dz = point[2] - pivot[2];
  return [point[0], pivot[1] + dy * cos - dz * sin, pivot[2] + dy * sin + dz * cos];
}

/**
 * 某一帧的姿态：参考姿态 → 摆臂 → 根位移。
 *
 * ⚠️ **顺序**：先摆臂（绕肩 / 绕肘），再整体平移 —— 手臂是**刚体链**（肘带动腕）。
 *
 * @param swing 摆臂角（**弧度**，绕 X 轴）
 * @param dx 根位移 X（米）
 * @param dz 根位移 Z（米）
 * @returns 该帧的姿态（世界坐标）
 */
function poseForFrame(swing: number, dx: number, dz: number): Pose {
  const lShoulder = REFERENCE_POSE.l_shoulder;
  const rShoulder = REFERENCE_POSE.r_shoulder;
  const lElbow = rotateSagittal(REFERENCE_POSE.l_elbow, lShoulder, swing);
  const rElbow = rotateSagittal(REFERENCE_POSE.r_elbow, rShoulder, swing);
  const lWrist = rotateSagittal(REFERENCE_POSE.l_wrist, lElbow, swing);
  const rWrist = rotateSagittal(REFERENCE_POSE.r_wrist, rElbow, swing);
  const local: Pose = {
    hips: translate(REFERENCE_POSE.hips, dx, dz),
    spine: translate(REFERENCE_POSE.spine, dx, dz),
    chest: translate(REFERENCE_POSE.chest, dx, dz),
    neck: translate(REFERENCE_POSE.neck, dx, dz),
    head: translate(REFERENCE_POSE.head, dx, dz),
    l_shoulder: translate(lShoulder, dx, dz),
    l_elbow: translate(lElbow, dx, dz),
    l_wrist: translate(lWrist, dx, dz),
    r_shoulder: translate(rShoulder, dx, dz),
    r_elbow: translate(rElbow, dx, dz),
    r_wrist: translate(rWrist, dx, dz),
    l_hip: translate(REFERENCE_POSE.l_hip, dx, dz),
    l_knee: translate(REFERENCE_POSE.l_knee, dx, dz),
    l_ankle: translate(REFERENCE_POSE.l_ankle, dx, dz),
    l_toe: translate(REFERENCE_POSE.l_toe, dx, dz),
    r_hip: translate(REFERENCE_POSE.r_hip, dx, dz),
    r_knee: translate(REFERENCE_POSE.r_knee, dx, dz),
    r_ankle: translate(REFERENCE_POSE.r_ankle, dx, dz),
    r_toe: translate(REFERENCE_POSE.r_toe, dx, dz),
  };
  // ⚠️ **接地**：把**推导出的**髋高（`AGENTS.md` §3.1 的 `hip_height(t)`）加到每个关节上
  //   → 最低脚**恰好**落在 y = 0（「脚着地假设」）。
  //   ⚠️ 这里**没有**任何写死的髋高 —— 参考姿态只描述**相对几何**，高度由脚推导（审计 AB5）。
  return liftPose(local, deriveHipHeight(REFERENCE_POSE));
}

/**
 * 根位移的线性插值（第 0 帧在起点、末帧在终点）。
 *
 * @param from 起点（x, z，米）
 * @param to 终点（x, z，米）
 * @param t 插值参数（0 ~ 1）
 * @returns 该参数下的根位置（x, z，米）
 */
function lerpRoot(
  from: readonly [number, number],
  to: readonly [number, number],
  t: number,
): readonly [number, number] {
  return [from[0] + (to[0] - from[0]) * t, from[1] + (to[1] - from[1]) * t];
}

/* -------------------------------------------------------------------------- */
/* 二进制                                                                      */
/* -------------------------------------------------------------------------- */

/**
 * full 轨的生成参数。
 */
interface FullTrackOptions {
  /** 帧数。 */
  readonly frames: number;
  /** 起点根位置（x, z，米）。 */
  readonly rootFrom: readonly [number, number];
  /** 终点根位置（x, z，米）。 */
  readonly rootTo: readonly [number, number];
  /** 逐帧摆臂角（**弧度**）—— 不摆臂就传 `() => 0`。 */
  readonly swing: (frame: number) => number;
  /** 逐帧朝向（**弧度**）—— 必须落在**扇区中心**。 */
  readonly facing: (frame: number) => number;
}

/**
 * 生成一条 full 轨的数据（19 关节 + conf + facing，stride = 77）。
 *
 * @param options 生成参数
 * @returns 每帧 77 个 float 的扁平数组
 */
function buildFullTrack(options: FullTrackOptions): number[] {
  const values: number[] = new Array<number>(options.frames * FULL_STRIDE).fill(0);
  const last = options.frames > 1 ? options.frames - 1 : 0;
  for (let frame = 0; frame < options.frames; frame += 1) {
    const t = options.frames > 1 ? frame / last : 0;
    const root = lerpRoot(options.rootFrom, options.rootTo, t);
    const pose = poseForFrame(options.swing(frame), root[0], root[1]);
    const base = frame * FULL_STRIDE;
    for (let joint = 0; joint < JOINT_COUNT; joint += 1) {
      const name = SKELETON.joint_names[joint];
      if (name === undefined) throw new Error(`关节下标 ${joint} 越界`);
      const point = pose[name];
      const offset = base + joint * XYZ_STRIDE;
      values[offset] = quantize(point[0]);
      values[offset + 1] = quantize(point[1]);
      values[offset + 2] = quantize(point[2]);
      values[base + CONF_OFFSET + joint] = CONFIDENCES[name];
    }
    // ⚠️ **facing 不量化**：取值只有 0 与 π（都是精确可表示的常量）
    //   → 量化会把 π 变成 3.1416（偏 1e-5），没必要。
    values[base + FACING_OFFSET] = options.facing(frame);
  }
  return values;
}

/**
 * root 轨的生成参数。
 */
interface RootTrackOptions {
  /** 帧数。 */
  readonly frames: number;
  /** 起点根位置（x, z，米）。 */
  readonly rootFrom: readonly [number, number];
  /** 终点根位置（x, z，米）。 */
  readonly rootTo: readonly [number, number];
  /** 逐帧朝向（**弧度**）。 */
  readonly facing: (frame: number) => number;
}

/**
 * 生成一条 root 轨的数据（x, z, facing，stride = 3）。
 *
 * @param options 生成参数
 * @returns 每帧 3 个 float 的扁平数组
 */
function buildRootTrack(options: RootTrackOptions): number[] {
  const values: number[] = new Array<number>(options.frames * ROOT_STRIDE).fill(0);
  const last = options.frames > 1 ? options.frames - 1 : 0;
  for (let frame = 0; frame < options.frames; frame += 1) {
    const t = options.frames > 1 ? frame / last : 0;
    const root = lerpRoot(options.rootFrom, options.rootTo, t);
    const base = frame * ROOT_STRIDE;
    values[base] = quantize(root[0]);
    values[base + 1] = quantize(root[1]);
    values[base + ROOT_FACING_OFFSET] = options.facing(frame);
  }
  return values;
}

/**
 * 把 float 数组编码成 **little-endian float32** 字节。
 *
 * ⚠️ **为什么不用 `new Float32Array(...)` 直接写盘**：那个数组是**平台字节序**
 *   （大端机上就是大端）→ 契约要求 little-endian（`AGENTS.md` §3.3）。
 *
 * @param values float 值（按帧排列）
 * @returns 字节数组
 */
function toLittleEndianBytes(values: number[]): Uint8Array {
  const source = new Float32Array(values);
  const buffer = new ArrayBuffer(source.length * FLOAT32_BYTES);
  const view = new DataView(buffer);
  for (let index = 0; index < source.length; index += 1) {
    const value = source[index];
    if (value === undefined) throw new RangeError(`下标 ${index} 越界`);
    view.setFloat32(index * FLOAT32_BYTES, value, true);
  }
  return new Uint8Array(buffer);
}

/* -------------------------------------------------------------------------- */
/* fixture 描述                                                                */
/* -------------------------------------------------------------------------- */

/** 一个二进制产物。 */
interface BinaryOutput {
  /** 相对 fixture 目录的路径（如 `motion/center.bin`）。 */
  readonly path: string;
  /** 字节内容。 */
  readonly bytes: Uint8Array;
}

/** `fixture-meta.json` 里的一条轨记录（`packages/material/fixtures/README.md` §6）。 */
interface TrackMeta {
  /** 成员 id。 */
  readonly member_id: string;
  /** 轨类型。 */
  readonly kind: 'full' | 'root';
  /** 包内相对路径。 */
  readonly data: string;
  /** 全局帧序列上的起始帧。 */
  readonly start_index: number;
  /** 轨长（帧）= `frame_count − start_index`。 */
  readonly frames: number;
  /** 每帧 float 数（77 / 3）。 */
  readonly stride: number;
  /** 字节数 = `frames × stride × 4`。 */
  readonly bytes: number;
  /** 归一化后的 `scale`（**只对 full 轨有意义**）。 */
  readonly scale?: number;
}

/** `fixture-meta.json` 的内容。 */
interface FixtureMeta {
  /** fixture 名。 */
  readonly fixture: string;
  /** 产出它的生成器版本。 */
  readonly generator: string;
  /** 帧率（秒⁻¹）。 */
  readonly fps: number;
  /** 总帧数。 */
  readonly frame_count: number;
  /** 各轨的期望值。 */
  readonly tracks: readonly TrackMeta[];
}

/** 一个 fixture 的完整产物。 */
interface FixtureOutput {
  /** 目录名。 */
  readonly directory: string;
  /** `package.json` 的内容。 */
  readonly packageJson: unknown;
  /** `fixture-meta.json` 的内容。 */
  readonly meta: FixtureMeta;
  /** 二进制产物。 */
  readonly binaries: readonly BinaryOutput[];
}

/** 覆盖区间（**秒**，`end` 是**开区间**）。 */
interface OverrideSpec {
  /** 成员 id。 */
  readonly member_id: string;
  /** 区间起始（秒，闭）。 */
  readonly start: number;
  /** 区间结束（秒，**开**）。 */
  readonly end: number;
  /** 覆盖原因。 */
  readonly reason: 'manual_flip' | 'manual_point' | 'temporal_disambig';
}

/** `v1-full` 的中心成员覆盖区间（**秒**）—— 帧区间 = `[start × fps, end × fps)` = 第 30 ~ 44 帧。 */
const FULL_OVERRIDE: OverrideSpec = {
  member_id: 'center',
  start: 1.0,
  end: 1.5,
  reason: 'manual_flip',
};

/**
 * 逐帧朝向：覆盖区间内取 π（**扇区中心** = 5 点），区间外取 0（1 点）。
 *
 * ⚠️ **姿态不跟着转** —— 这正是「人工覆盖」的语义：`facing` 是**权威的标注量**，
 *   而身体取自关节坐标 → 覆盖区间**故意**不满足不变式 ⑧ → 断言要按记录跳过。
 *
 * @param fps 帧率（秒⁻¹）
 * @param override 覆盖区间
 * @returns 逐帧朝向（弧度）
 */
function facingWithOverride(fps: number, override: OverrideSpec): (frame: number) => number {
  const startFrame = Math.round(override.start * fps);
  const endFrame = Math.round(override.end * fps);
  return (frame: number): number =>
    frame >= startFrame && frame < endFrame ? PI : 0;
}

/**
 * 逐帧摆臂角（**弧度**）。
 *
 * @param frame 全局帧号
 * @returns 摆臂角（弧度）
 */
function swingAngle(frame: number): number {
  return ARM_SWING_AMPLITUDE * dsin((TWO_PI * frame) / ARM_SWING_PERIOD_FRAMES);
}

/* -------------------------------------------------------------------------- */
/* 四个 fixture                                                                */
/* -------------------------------------------------------------------------- */

/**
 * `v1-minimal` —— **只有必填字段**（`fixtures/README.md` §7.1）。
 *
 * ⚠️ **刻意缺省**：`stage_rotation` / `choreo.duration` / `choreo.members` /
 *   `choreo.formation_events` / `annotations` / `derived` —— 验证「可选字段缺失不崩」。
 * ⚠️ **它就是「正对镜头的假人偶」测试数据**：站立、`facing = 0`、身体朝 +Z
 *   → 供 **T10 的镜像守门 ①**（解剖学左手必须出现在画面右侧）当输入。
 */
function buildMinimalFixture(): FixtureOutput {
  const frames = 3;
  const data = 'motion/solo.bin';
  const bytes = toLittleEndianBytes(
    buildFullTrack({
      frames,
      rootFrom: [0, 0],
      rootTo: [0, 0],
      swing: () => 0,
      facing: () => 0,
    }),
  );
  return {
    directory: 'v1-minimal',
    packageJson: {
      schema_version: 1,
      id: 'fixture_minimal__fancam__edit01',
      song: { version_type: 'fancam' },
      source: {
        kind: 'editorial',
        url: 'https://example.com/fixtures/v1-minimal',
        license: 'owned',
      },
      beats: {
        bpm: 120,
        offset: 0,
        beats: [0, 0.5],
        downbeats: [0],
        eight_counts: [],
      },
      choreo: {
        fps: FPS,
        frame_count: frames,
        tracks: [
          {
            member_id: 'solo',
            kind: 'full',
            skeleton: SKELETON,
            data,
            start_index: 0,
          },
        ],
      },
    },
    meta: {
      fixture: 'v1-minimal',
      generator: GENERATOR_NAME,
      fps: FPS,
      frame_count: frames,
      tracks: [
        {
          member_id: 'solo',
          kind: 'full',
          data,
          start_index: 0,
          frames,
          stride: strideOf('full'),
          bytes: bytes.byteLength,
          scale: SCALE,
        },
      ],
    },
    binaries: [{ path: data, bytes }],
  };
}

/**
 * `v1-full` —— **全字段路径**（`fixtures/README.md` §7.2）。
 *
 * ⚠️ `license_evidence` 是**形状占位**（`license/authorization.eml` 不指向真实文件）
 *   —— 凭证实体在 `workspace/materials/<id>/license/`，**不随 CDN 分发**（`AGENTS.md` §5.4）。
 * ⚠️ `derived` 的四个路径同样是占位（导出阶段才产生）→ **fixture 不落地这些文件**。
 */
function buildFullFixture(): FixtureOutput {
  const frames = 120;
  const centerData = 'motion/center.bin';
  const leftData = 'motion/left.root.bin';
  const rightData = 'motion/right.root.bin';
  const centerBytes = toLittleEndianBytes(
    buildFullTrack({
      frames,
      rootFrom: [0, 0.4],
      rootTo: [0, 0.4],
      swing: swingAngle,
      facing: facingWithOverride(FPS, FULL_OVERRIDE),
    }),
  );
  const leftBytes = toLittleEndianBytes(
    buildRootTrack({
      frames,
      rootFrom: [-0.6, 0],
      rootTo: [-0.4, 0.6],
      facing: () => 0,
    }),
  );
  const rightBytes = toLittleEndianBytes(
    buildRootTrack({
      frames,
      rootFrom: [0.6, 0],
      rootTo: [0.4, 0.6],
      facing: () => 0,
    }),
  );
  return {
    directory: 'v1-full',
    packageJson: {
      schema_version: 1,
      id: 'fixture_full__music_show__edit01',
      stage_rotation: 0,
      song: {
        title: 'Fixture Full',
        title_ko: null,
        artist: 'Fixture Artist',
        group: 'Fixture Group',
        version_type: 'music_show',
        official_url: 'https://example.com/fixtures/v1-full/song',
        choreographer: null,
        release_date: '2026-12-26',
        tags: ['fixture', 'music_show'],
      },
      source: {
        kind: 'editorial',
        url: 'https://example.com/fixtures/v1-full',
        license: 'owned',
        license_note: null,
        license_evidence: 'license/authorization.eml',
        contributor: null,
        reviewer: 'fixture_author',
        reviewed_at: '2026-12-26',
        captured_at: '2026-12-26',
      },
      beats: {
        bpm: 120,
        offset: 0,
        beats: [0, 0.5, 1, 1.5, 2, 2.5, 3, 3.5],
        downbeats: [0, 2],
        eight_counts: [
          { index: 1, start: 0, end: 4, beat_start: 0, beat_end: 7, label: '1' },
        ],
      },
      choreo: {
        fps: FPS,
        duration: 4,
        frame_count: frames,
        tracks: [
          {
            member_id: 'center',
            kind: 'full',
            skeleton: SKELETON,
            data: centerData,
            start_index: 0,
          },
          { member_id: 'left', kind: 'root', data: leftData, start_index: 0 },
          { member_id: 'right', kind: 'root', data: rightData, start_index: 0 },
        ],
        members: [
          { member_id: 'center', name: '成员A', role: 'center' },
          { member_id: 'left', name: '成员B', role: 'left' },
          { member_id: 'right', name: '成员C', role: 'right' },
        ],
        formation_events: [
          { t: 1, type: 'formation_change', note: '一字变 V 形' },
          { t: 2, type: 'formation_change', note: 'V 形变横排' },
        ],
      },
      annotations: {
        sections: [{ label: 'chorus', name: '副歌', start: 0, end: 4 }],
        point_part: { start: 1, end: 2 },
        cues: [
          { t: 0, type: 'count_in', note: '预备拍' },
          { t: 2, type: 'cue', note: '进副歌' },
        ],
        facing_overrides: [
          {
            member_id: FULL_OVERRIDE.member_id,
            start: FULL_OVERRIDE.start,
            end: FULL_OVERRIDE.end,
            reason: FULL_OVERRIDE.reason,
          },
        ],
      },
      derived: {
        landscape_video: 'derived/landscape.mp4',
        portrait_video: 'derived/portrait.mp4',
        formation_image: 'derived/formation.png',
        cover: 'derived/cover.jpg',
      },
    },
    meta: {
      fixture: 'v1-full',
      generator: GENERATOR_NAME,
      fps: FPS,
      frame_count: frames,
      tracks: [
        {
          member_id: 'center',
          kind: 'full',
          data: centerData,
          start_index: 0,
          frames,
          stride: strideOf('full'),
          bytes: centerBytes.byteLength,
          scale: SCALE,
        },
        {
          member_id: 'left',
          kind: 'root',
          data: leftData,
          start_index: 0,
          frames,
          stride: strideOf('root'),
          bytes: leftBytes.byteLength,
        },
        {
          member_id: 'right',
          kind: 'root',
          data: rightData,
          start_index: 0,
          frames,
          stride: strideOf('root'),
          bytes: rightBytes.byteLength,
        },
      ],
    },
    binaries: [
      { path: centerData, bytes: centerBytes },
      { path: leftData, bytes: leftBytes },
      { path: rightData, bytes: rightBytes },
    ],
  };
}

/**
 * `v1-no-formation` —— 有骨架、无队形（`fixtures/README.md` §7.3）。
 *
 * ⚠️ **刻意缺省**：root 轨、`formation_events`、`stage_rotation`、`derived`、`duration`、`annotations`。
 * ⚠️ `members` **保留**（只记身份，不记位置）—— 「没有队形」= **没有走位数据**，不是「不知道有谁」。
 */
function buildNoFormationFixture(): FixtureOutput {
  const frames = 60;
  const data = 'motion/solo.bin';
  const bytes = toLittleEndianBytes(
    buildFullTrack({
      frames,
      rootFrom: [0, 0],
      rootTo: [0, 0],
      swing: swingAngle,
      facing: () => 0,
    }),
  );
  return {
    directory: 'v1-no-formation',
    packageJson: {
      schema_version: 1,
      id: 'fixture_no_formation__live__edit01',
      song: { version_type: 'live' },
      source: {
        kind: 'editorial',
        url: 'https://example.com/fixtures/v1-no-formation',
        license: 'owned',
      },
      beats: {
        bpm: 120,
        offset: 0,
        beats: [0],
        downbeats: [0],
        eight_counts: [],
      },
      choreo: {
        fps: FPS,
        frame_count: frames,
        tracks: [
          {
            member_id: 'solo',
            kind: 'full',
            skeleton: SKELETON,
            data,
            start_index: 0,
          },
        ],
        members: [{ member_id: 'solo', name: '成员A', role: 'solo' }],
      },
    },
    meta: {
      fixture: 'v1-no-formation',
      generator: GENERATOR_NAME,
      fps: FPS,
      frame_count: frames,
      tracks: [
        {
          member_id: 'solo',
          kind: 'full',
          data,
          start_index: 0,
          frames,
          stride: strideOf('full'),
          bytes: bytes.byteLength,
          scale: SCALE,
        },
      ],
    },
    binaries: [{ path: data, bytes }],
  };
}

/**
 * `v1-empty` —— 空素材（0 成员 / 0 帧，`fixtures/README.md` §7.4）。
 *
 * ⚠️ **没有 `motion/` 目录**（0 帧 = 0 字节 = 没有二进制）。
 * ⚠️ `choreo.tracks: []` **合法**（schema 的 `minItems: 0`）—— 否则验证不了「空态」。
 * ⚠️ `schema_version` **仍然必填**（解析器按它分派版本）。
 */
function buildEmptyFixture(): FixtureOutput {
  return {
    directory: 'v1-empty',
    packageJson: {
      schema_version: 1,
      id: 'fixture_empty__other__edit01',
      song: { version_type: 'other' },
      source: {
        kind: 'editorial',
        url: 'https://example.com/fixtures/v1-empty',
        license: 'owned',
      },
      beats: {
        bpm: 120,
        offset: 0,
        beats: [0],
        downbeats: [0],
        eight_counts: [],
      },
      choreo: {
        fps: FPS,
        frame_count: 0,
        tracks: [],
        members: [],
      },
      annotations: {
        sections: [],
        cues: [],
      },
    },
    meta: {
      fixture: 'v1-empty',
      generator: GENERATOR_NAME,
      fps: FPS,
      frame_count: 0,
      tracks: [],
    },
    binaries: [],
  };
}

/** 四个 fixture（**顺序即写入顺序**）。 */
const FIXTURES: readonly FixtureOutput[] = [
  buildMinimalFixture(),
  buildFullFixture(),
  buildNoFormationFixture(),
  buildEmptyFixture(),
];

/* -------------------------------------------------------------------------- */
/* 写盘                                                                        */
/* -------------------------------------------------------------------------- */

/**
 * 序列化成 JSON 文本（**缩进 2 + 末尾换行**）。
 *
 * @param value 待序列化的值
 * @returns JSON 文本
 */
function toJson(value: unknown): string {
  return `${JSON.stringify(value, null, 2)}\n`;
}

/**
 * 生成 4 个 fixture 到指定目录。
 *
 * ⚠️ **幂等**：每次先清掉该 fixture 的 `motion/` 目录（上一轮的残渣）
 *   → 连跑两次的产物**逐字节一致** → `git diff` 为空。
 *
 * @param root 输出根目录（默认 = 本文件所在目录）
 * @returns 写出的文件路径列表
 */
export function generateFixtures(root: string = FIXTURES_DIR): string[] {
  const written: string[] = [];
  for (const fixture of FIXTURES) {
    const directory = join(root, fixture.directory);
    rmSync(join(directory, 'motion'), { recursive: true, force: true });
    mkdirSync(directory, { recursive: true });
    const packagePath = join(directory, 'package.json');
    const metaPath = join(directory, 'fixture-meta.json');
    writeFileSync(packagePath, toJson(fixture.packageJson), 'utf8');
    writeFileSync(metaPath, toJson(fixture.meta), 'utf8');
    written.push(packagePath, metaPath);
    for (const binary of fixture.binaries) {
      const target = join(directory, binary.path);
      mkdirSync(dirname(target), { recursive: true });
      writeFileSync(target, binary.bytes);
      written.push(target);
    }
  }
  return written;
}

/**
 * 命令行入口。
 */
function main(): void {
  const written = generateFixtures(FIXTURES_DIR);
  console.log(`已生成 ${FIXTURES.length} 个 fixture（${written.length} 个文件）→ ${FIXTURES_DIR}`);
}

// ⚠️ **只在直接运行时执行**（被测试 import 时不跑 —— 否则 import 就有副作用）。
if (process.argv[1] !== undefined && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main();
}
