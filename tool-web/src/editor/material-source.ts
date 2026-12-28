/**
 * **编辑台的素材来源**（实施计划 **T22**）。
 *
 * ⚠️ **读包必须走共享层 `readMaterial`**（`@material/material/core/model`）
 *   → 版本分派 + 硬校验 + 轨长校验 **一处实现** → 工具端与产品端**认的是同一份包**
 *   （自己解析包 = 两处各认一份 → 基线守住的是**假数据**）。
 * ⚠️ **运动二进制的键 = 包内相对路径**（与写包侧一致 · `AGENTS.md` §3.3）。
 * ⚠️ **失败不许静默**：后端给 **404 + 拒因码** → 这里**原样抛出**（界面据此提示），
 *   **绝不**返回一份空包（空包 = 界面看起来「正常」→ 后面每一步都错、且**不报错**）。
 */
import {
  readMaterial,
  TrackAccessError,
  type FullTrackView,
  type Material,
} from '@material/material/core/model';
import { DEFAULT_CONFIDENCE_THRESHOLD } from '@material/material/player';

import { fetchMaterialMotion, fetchMaterialPackage } from '../api/client';
import { collectLowConfidenceSpans } from './confidence';
import type { FormationEntry } from './formation-model';
import { narrowCues, narrowPointPart, narrowSections } from './narrow-annotations';
import { buildTimelineModel, type TimelineInput, type TimelineModel } from './timeline-model';

/** 一条轨的**成员 id** 与**包内相对路径**。 */
export interface MotionEntry {
  /** 成员 id。 */
  readonly memberId: string;
  /** 轨数据的包内相对路径（如 `motion/center.bin`）。 */
  readonly data: string;
}

/**
 * 从**未经信任**的包 JSON 里取出每条轨的「成员 id + 包内相对路径」。
 *
 * ⚠️ **为什么自己收窄**：包 JSON 是**未经信任**的（后端原样返回）→ 直接当对象用
 *   = 运行时炸。
 * ⚠️ **为什么与 `harness/fixture-loader.ts` 各写一份**：harness 是**独立入口**
 *   （自己的 vite 入口 + 自己的静态服务）→ **不许动它**（门禁 ⑫-4 的独立入口）；
 *   本文件服务的是**编辑台**这条链路 → 两边各写一小段**只读**的收窄，
 *   **不共享状态**（共享 = 把两个入口绑在一起 → 改一个动两个）。
 *
 * @param pkg 包 JSON（未经信任）
 * @returns 轨条目（保序）
 */
export function collectMotionEntries(pkg: unknown): readonly MotionEntry[] {
  if (typeof pkg !== 'object' || pkg === null) return [];
  const choreo = (pkg as { choreo?: unknown }).choreo;
  if (typeof choreo !== 'object' || choreo === null) return [];
  const tracks = (choreo as { tracks?: unknown }).tracks;
  if (!Array.isArray(tracks)) return [];
  const entries: MotionEntry[] = [];
  for (const track of tracks) {
    if (typeof track !== 'object' || track === null) continue;
    const record = track as Record<string, unknown>;
    if (typeof record.member_id !== 'string') continue;
    if (typeof record.data !== 'string' || record.data === '') continue;
    entries.push({ memberId: record.member_id, data: record.data });
  }
  return entries;
}

/**
 * 从**后端**读一条素材的**运行时包**（包 + 全部轨）。
 *
 * @param materialId 素材 id
 * @returns 运行时素材包
 */
export async function loadEditorMaterial(materialId: string): Promise<Material> {
  const pkg: unknown = await fetchMaterialPackage(materialId);
  const motion: Record<string, ArrayBuffer> = {};
  for (const entry of collectMotionEntries(pkg)) {
    motion[entry.data] = await fetchMaterialMotion(materialId, entry.memberId);
  }
  return readMaterial(pkg, motion);
}

/**
 * 由**运行时包**建出时间轴的输入（**读什么一律从包里读**）。
 *
 * @param material 运行时素材包
 * @returns 时间轴输入
 */
export function buildTimelineInput(material: Material): TimelineInput {
  const annotations = material.annotations;
  const formationEvents = material.choreo.formation_events ?? [];
  return {
    fps: material.choreo.fps,
    frameCount: material.choreo.frame_count,
    duration: material.duration,
    beats: material.beats.beats,
    downbeats: material.beats.downbeats,
    eightCounts: material.beats.eight_counts.map((count) => ({
      index: count.index,
      start: count.start,
      end: count.end,
      beat_start: count.beat_start,
      beat_end: count.beat_end,
    })),
    sections: narrowSections(annotations?.sections),
    pointPart: narrowPointPart(annotations?.point_part),
    cues: narrowCues(annotations?.cues),
    formationEvents: formationEvents.map((event) => ({
      t: event.t,
      type: event.type,
      ...(event.note === undefined ? {} : { note: event.note }),
    })),
    // ⚠️ **阈值用共享层那一份**（前端不许自带一个）。
    // ⚠️ **只有 full 轨带关节置信度**（root 轨只有走位与朝向）→ 先滤掉。
    lowConfidence: collectLowConfidenceSpans(
      material.tracks.filter((track): track is FullTrackView => track.kind === 'full'),
      DEFAULT_CONFIDENCE_THRESHOLD,
    ),
  };
}

/**
 * 读出**各成员在某帧的走位**（俯视队形图的数据来源）。
 *
 * ⚠️ **走位只从 root 轨读**（`getRoot` → `{x, z}`）→ **不另存一份**（`AGENTS.md` §3.1：
 *   root = 角色在世界坐标里的位置）。
 * ⚠️ **该轨不覆盖这一帧时跳过**（成员还没入场 / 已退场）→ 越界是**抛错**的
 *   （core 的 `TrackAccessError`）→ 这里**只**吞这一种错，其余照旧抛出。
 *
 * @param material 运行时素材包
 * @param frame 全局帧号
 * @returns 成员走位列表（**保序**）
 */
export function readFormationEntries(
  material: Material,
  frame: number,
): readonly FormationEntry[] {
  const entries: FormationEntry[] = [];
  for (const track of material.tracks) {
    try {
      const root = track.getRoot(frame);
      entries.push({ memberId: track.memberId, x: root.x, z: root.z });
    } catch (cause) {
      if (!(cause instanceof TrackAccessError)) throw cause;
      continue;
    }
  }
  return entries;
}

/**
 * 由**运行时包**建出时间轴模型。
 *
 * @param material 运行时素材包
 * @returns 时间轴模型
 */
export function buildEditorTimeline(material: Material): TimelineModel {
  return buildTimelineModel(buildTimelineInput(material));
}
