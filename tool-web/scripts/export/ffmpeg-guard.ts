/**
 * **ffmpeg 子进程的失败判定 + 带背压的写入**（实施计划 **§11** · 阶段 ⑧ · **审计 CC1 · P1**）。
 *
 * ⚠️ **为什么要有这一份**（**实测** · ffmpeg 9.0.2 · Windows · 2027-01-02）：
 *   ffmpeg **拒覆盖已存在的输出文件**时，stderr 打印
 *   `File '...' already exists. Exiting.` + `Error opening output file ...`
 *   **却报告退出码 0** → 驱动里「`code !== 0` 才算失败」**抓不到**
 *   → ① **旧产物冒充新产物**（素材状态位被推进到 `exported`，而内容根本没重导 · **不报错**）；
 *   ② 往**已经死掉**的子进程写 stdin 时 `drain` **永不到来** → **驱动挂死** → 占住导出队列。
 *
 * ⚠️ **因此失败有两路判据**（**不许只靠退出码**）：
 *   ① **stderr 的致命字样**（`detectFfmpegFailure`）→ **当场**判失败；
 *   ② **子进程提前退出**（stdin 的 `error` 事件 / 非零退出码）→ **当场**判失败（**不许挂死**）。
 *
 * ⚠️ **判据分型**：**拒绝型**（这些形态**必须**判成失败 · 不许放过）。
 * ⚠️ **本模块只跑在 Node 侧**（导出驱动）→ 不进浏览器包。
 */

import { setTimeout as delay } from 'node:timers/promises';

/** **已知致命字样**（ffmpeg 的 stderr · 逐条来自实测输出）。 */
const FATAL_STDERR_PATTERNS: readonly { readonly pattern: RegExp; readonly reason: string }[] = [
  { pattern: /already exists/i, reason: '输出文件已存在（ffmpeg 拒覆盖）' },
  { pattern: /Error opening output file/i, reason: '打不开输出文件' },
  { pattern: /Conversion failed/i, reason: '转码失败' },
  { pattern: /Invalid data found when processing input/i, reason: '输入数据不合法' },
  { pattern: /Permission denied/i, reason: '没有写权限' },
  { pattern: /No space left on device/i, reason: '磁盘空间不足' },
];

/**
 * **stderr 里有没有致命字样**（**纯函数** · 可单测）。
 *
 * ⚠️ **为什么必须有它**：ffmpeg 拒覆盖时**退出码是 0** → 只看退出码**抓不到**。
 *
 * @param stderr ffmpeg 的 stderr（累计文本）
 * @returns 失败原因（`null` = 没看出致命字样）
 */
export function detectFfmpegFailure(stderr: string): string | null {
  for (const entry of FATAL_STDERR_PATTERNS) {
    if (entry.pattern.test(stderr)) return entry.reason;
  }
  return null;
}

/**
 * **失败信号**（一次导出里共享的那一个）。
 *
 * ⚠️ **一旦失败就永远失败**（后来的失败**不覆盖**先到的那个）。
 */
export interface FfmpegFailureGuard {
  /** **失败信号**（reject = 失败）。 */
  readonly failure: Promise<never>;
  /** **记一次失败**（只记第一次）。 */
  fail(reason: string): void;
  /** **把 stderr 喂进来**（**当场**判致命字样）。 */
  observeStderr(chunk: string): void;
  /** **累计的 stderr 全文**。 */
  stderr(): string;
  /** **stderr 的尾部**（报错正文用 · 限长）。 */
  stderrTail(): string;
}

/**
 * **造一个失败信号**。
 *
 * @returns 失败信号
 */
export function createFfmpegFailureGuard(): FfmpegFailureGuard {
  let rejectFailure: (error: Error) => void = () => {};
  let stderr = '';
  const failure = new Promise<never>((_resolve, reject) => {
    rejectFailure = reject;
  });
  // ⚠️ **未处理的 rejection** 会打断 Node 的退出 → 这里先挂一个空的 catch
  //   （真正的失败仍然由 `failure` 传给调用方）。
  failure.catch(() => undefined);
  const fail = (reason: string): void => {
    rejectFailure(new Error(`${reason}\nffmpeg stderr（尾部 800 字）：\n${stderr.slice(-800)}`));
  };
  return {
    failure,
    fail,
    observeStderr(chunk: string): void {
      stderr += chunk;
      const reason = detectFfmpegFailure(stderr);
      if (reason !== null) fail(`ffmpeg 失败：${reason}`);
    },
    stderr: (): string => stderr,
    stderrTail: (): string => stderr.slice(-800),
  };
}

/** **能吃字节的流**（只用到 `write` 与 `drain` · 结构类型 · 不依赖 node 的类型）。 */
export interface ByteSink {
  /** **写一段字节**（返回 false = 要等背压）。 */
  write(chunk: Uint8Array): boolean;
  /** **等一个事件**（这里只用 `drain`）。 */
  once(event: 'drain', listener: () => void): unknown;
}

/** **背压等待的上限**（毫秒）—— 超过它就**当场失败**（不许无限期挂着）。 */
export const DRAIN_TIMEOUT_MS = 60_000;

/**
 * **写一段字节并等背压**（**感知子进程提前退出**）。
 *
 * ⚠️ **为什么不能只等 `drain`**：子进程已经死掉时 `drain` **永不到来**
 * → 驱动**挂死** → 占住导出队列（审计 **CC1 · P1**）。
 * → 现在**三路竞速**：`drain` 到了 / 失败信号响了 / 背压超时。
 *
 * @param sink 子进程的 stdin
 * @param chunk 字节
 * @param guard 失败信号
 * @param timeoutMs 背压等待上限（毫秒）
 */
export async function writeWithBackpressure(
  sink: ByteSink,
  chunk: Uint8Array,
  guard: FfmpegFailureGuard,
  timeoutMs: number = DRAIN_TIMEOUT_MS,
): Promise<void> {
  if (sink.write(chunk)) return;
  const timeout = delay(timeoutMs, undefined, { ref: false }).then(() => {
    throw new Error(
      `写 ffmpeg 的 stdin 背压超时（${timeoutMs} ms）—— 子进程多半已经死了` +
        `（不许无限期挂着 · 审计 CC1）`,
    );
  });
  // ⚠️ **未处理的 rejection**：竞速已经结束之后这个 rejection 没人接 → 挂一个空的 catch
  //   （真正的失败仍然由竞速里的那份传递出去）。
  timeout.catch(() => undefined);
  await Promise.race([
    new Promise<void>((done) => {
      sink.once('drain', () => {
        done();
      });
    }),
    guard.failure,
    timeout,
  ]);
}
