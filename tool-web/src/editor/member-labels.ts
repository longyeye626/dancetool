/**
 * **成员显示名的唯一口径**（审计 **CB5 · P3**）。
 *
 * ⚠️ **为什么要有这个文件**：工具条的成员下拉与俯视队形图的成员标签**曾经各写各的**
 *   → 工具条显示「成员A / 成员B / 成员C」· 队形图显示「left / center / right」
 *   → **同一个成员在两处叫法不一样**（用户会以为是两个人）→ 现在**一份映射**、两处都用。
 *
 * ⚠️ **真值 = 包内 `choreo.members[]`**（`name` 可缺省 → 缺了就退回成员 id）。
 */

/** 包内 `choreo.members[]` 的一项（**只取这两个字段** → 便于单测构造）。 */
export interface MemberNameEntry {
  /** 成员 id。 */
  readonly member_id: string;
  /** 成员显示名（**可缺省**）。 */
  readonly name?: string | undefined;
}

/**
 * **成员 id → 显示名**（**缺名时不出现这个键** → 调用方退回成员 id）。
 *
 * @param members 包内的成员名单
 * @returns 映射（只含**有名字**的成员）
 */
export function memberLabelMap(
  members: readonly MemberNameEntry[],
): ReadonlyMap<string, string> {
  const names = new Map<string, string>();
  for (const member of members) {
    // ⚠️ **空名也当缺名**（schema 里 `name` 可缺省；空串没有显示价值）。
    if (typeof member.name === 'string' && member.name !== '') {
      names.set(member.member_id, member.name);
    }
  }
  return names;
}

/**
 * **一个成员的显示名**（缺名 → **退回成员 id**）。
 *
 * @param memberId 成员 id
 * @param names 显示名映射
 * @returns 显示名
 */
export function memberLabel(memberId: string, names: ReadonlyMap<string, string>): string {
  return names.get(memberId) ?? memberId;
}
