/**
 * **写回失败的文案**（纯函数 · 实施计划 **T24** · 审计 **BU2 · P3**）。
 *
 * ⚠️ **为什么抽成独立模块**：本仓**无 jsdom**（且**不新增依赖**）→ 可测的那一半
 *   必须抽成**纯函数**（计划 §7.4 的口径）→ 「失败要**如实汇报**」这一条
 *   **不许**只靠源码级守卫（`toContain` 抓不到「文案被换成通用语」）。
 *
 * ⚠️ **必须转述后端的诊断正文**（`serverDetail`）：后端在批量写回失败时写明
 *   「**已回滚（没有任何成员被改动）**」→ 界面**原样转述** → 用户看到的是
 *   「一个成员都没改」，而不是一句含混的「失败」（**部分失败必须如实说**）。
 */
import { ApiError } from '../api/client';

/**
 * 把异常变成一句话（给界面看）。
 *
 * ⚠️ **取值顺序**：后端正文 → 拒因码 → 兜底文案。
 *   后端正文**最具体**（「已回滚 / 没有任何成员被改动 / 哪条路径越界」）→
 *   拒因码是**机器可读**的那一份（界面按它分流）→ 都没有才说「未知原因」。
 *
 * @param cause 异常
 * @returns 文案（**给界面直接显示**）
 */
export function describeMotionError(cause: unknown): string {
  if (cause instanceof ApiError) {
    return (
      '运动数据写回失败（HTTP ' +
      cause.status +
      '）：' +
      (cause.serverDetail ?? cause.reason ?? '未知原因')
    );
  }
  return cause instanceof Error ? cause.message : String(cause);
}
