/**
 * **ffmpeg 子进程的失败判定 + 带背压的写入**（实施计划 **§11** · 阶段 ⑧ ·
 * **审计 CC1 · P1** · **判据收紧：CF2 · P3**）。
 *
 * ⚠️ **为什么要有这一份**（**实测** · ffmpeg 9.0.2 · Windows · 2027-01-02）：
 *   ffmpeg **拒覆盖已存在的输出文件**时，stderr 打印
 *   `File '...' already exists. Exiting.` + `Error opening output file ...`
 *   **却报告退出码 0** → 驱动里「`code !== 0` 才算失败」**抓不到**
 *   → ① **旧产物冒充新产物**（素材状态位被推进到 `exported`，而内容根本没重导 · **不报错**）；
 *   ② 往**已经死掉**的子进程写 stdin 时 `drain` **永不到来** → **驱动挂死** → 占住导出队列。
 *
 * ⚠️ **失败有三路判据**（**不许只靠退出码**）：
 *   ① **子进程提前退出**（stdin 的 `error` event / 非零退出码）→ **当场**判失败（**不许挂死**）；
 *   ② **stderr 的致命字样**（行级锚定 · 见下）→ **记下**并**中止喂帧**（不许往死管道里继续写）；
 *   ③ **收尾裁决**（`resolveFfmpegFailure`）→ **先看退出码**；
 *      **退出码非 0 → 走退出码那一路**；**只有退出码是 0** 才去看致命行。
 *
 * ⚠️ **致命字样为什么改成「行级锚定」**（审计 **CF2 · P3**）：
 *   判据原本是**整段 stderr 的子串匹配** → **输出路径**里含 `already exists` 之类字样时
 *   （比如产物目录叫 `.../already exists/`）**成功**会被判成失败
 *   （审计方实测：**当前不可达** —— 素材 id 只允许 `[a-z0-9_]` → 不含空格；
 *   但**判据本身有缝就该收紧**，不能靠「输入恰好合法」兜着）。
 *   → 现在**逐行**判，且每条都**锚在行首 / 行尾**（ffmpeg **自己那条消息**的形状）
 *     → 成功路径的横幅行（`Output #0, mp4, to '...':`）**不会**命中。
 *
 * ⚠️ **判据分型**：**拒绝型**（这些形态**必须**判成失败 · 不许放过）。
 * ⚠️ **本模块只跑在 Node 侧**（导出驱动）→ 不进浏览器包。
 */

import { setTimeout as delay } from 'node:timers/promises';

/** **一条致命字样的行级锚定规则**。 */
interface FatalStderrPattern {
  /**
   * **行级锚定的正则**。
   *
   * ⚠️ **只在单行上匹配**（不许拿整段 stderr 去 `includes` / `test`）
   *   → 输出路径里带字样时**不会**误伤（审计 **CF2**）。
   */
  readonly pattern: RegExp;
  /** **失败原因**（给使用者看的中文）。 */
  readonly reason: string;
}

/**
 * **已知致命字样**（ffmpeg 的 stderr · 逐条来自实测输出 · **行级锚定**）。
 *
 * ⚠️ **为什么不是「整行等于」**：ffmpeg 的真实输出**带路径前缀**
 *   （`File 'D:/out/landscape.mp4' already exists. Exiting.`）→ 整行等于**永远匹配不上**
 *   → 只能锚在**行首的消息头**（`File` / `Error opening output file` / …）或**行尾**。
 * ⚠️ **为什么这两条锚在行尾**：ffmpeg 把权限 / 空间不足写在**行尾**
 *   （`Error opening output file xxx: Permission denied`）→ 行首锚定**匹配不上**。
 */
const FATAL_STDERR_PATTERNS: readonly FatalStderrPattern[] = [
  // ffmpeg 拒覆盖时打印：`File 'D:/out/landscape.mp4' already exists. Exiting.`
  { pattern: /^File\b.*\balready exists\./i, reason: '输出文件已存在（ffmpeg 拒覆盖）' },
  { pattern: /^Error opening output file\b/i, reason: '打不开输出文件' },
  { pattern: /^Conversion failed\b/i, reason: '转码失败' },
  { pattern: /^Invalid data found when processing input\b/i, reason: '输入数据不合法' },
  { pattern: /\bPermission denied\s*$/i, reason: '没有写权限' },
  { pattern: /\bNo space left on device\s*$/i, reason: '磁盘空间不足' },
];

/**
 * **判一行是不是致命行**（**纯函数** · 行级锚定）。
 *
 * @param line 单行 stderr（**不含**换行符）
 * @returns 失败原因（`null` = 这一行不是致命行）
 */
export function matchFatalStderrLine(line: string): string | null {
  const trimmed = line.trim();
  if (trimmed === '') return null;
  for (const entry of FATAL_STDERR_PATTERNS) {
    if (entry.pattern.test(trimmed)) return entry.reason;
  }
  return null;
}

/**
 * **stderr 里有没有致命行**（**纯函数** · 可单测 · **逐行**判）。
 *
 * ⚠️ **为什么必须逐行**（审计 **CF2**）：原来是对**整段** stderr 做子串匹配
 *   → **输出路径**含 `already exists` 之类字样时**成功**会被判成失败。
 *
 * @param stderr ffmpeg 的 stderr（累计文本）
 * @returns 失败原因（`null` = 没看出致命行）
 */
export function detectFfmpegFailure(stderr: string): string | null {
  for (const line of stderr.split('\n')) {
    const reason = matchFatalStderrLine(line);
    if (reason !== null) return reason;
  }
  return null;
}

/**
 * **一次导出的失败裁决**（**纯函数**）。
 */
export type FfmpegFailureVerdict =
  | { readonly kind: 'exit_code'; readonly exitCode: number }
  | { readonly kind: 'fatal_stderr'; readonly reason: string };

/**
 * **收尾裁决**（**退出码优先** · 审计 **CF2**）。
 *
 * ⚠️ **口径**：**退出码非 0 → 走退出码那一路**（致命行**不抢**裁决权）；
 *   **只有退出码是 0**（ffmpeg 拒覆盖却报 0 的那一路）才去看致命行。
 *
 * @param exitCode 子进程退出码
 * @param stderr 累计 stderr
 * @returns 裁决结果（`null` = 成功）
 */
export function resolveFfmpegFailure(
  exitCode: number,
  stderr: string,
): FfmpegFailureVerdict | null {
  if (exitCode !== 0) return { kind: 'exit_code', exitCode };
  const reason = detectFfmpegFailure(stderr);
  return reason === null ? null : { kind: 'fatal_stderr', reason };
}

/**
 * **致命行出现了**（**软信号** · 不抢裁决权）。
 *
 * ⚠️ **为什么不直接 reject 失败信号**：裁决要**退出码**才能做（审计 **CF2**）
 *   → 致命行只**中止喂帧**并**记下原因**，最终由 `resolveFfmpegFailure` 定音。
 */
export class FatalStderrError extends Error {
  /** **致命行的原因**。 */
  readonly fatalReason: string;

  /**
   * @param reason 致命行的原因
   */
  constructor(reason: string) {
    super(`ffmpeg 失败：${reason}`);
    this.name = 'FatalStderrError';
    this.fatalReason = reason;
  }
}

/**
 * **失败信号**（一次导出里共享的那一个）。
 *
 * ⚠️ **一旦失败就永远失败**（后来的失败**不覆盖**先到的那个）。
 */
export interface FfmpegFailureGuard {
  /** **失败信号**（reject = 失败 · 只由**硬失败**触发：stdin 断开 / 非零退出）。 */
  readonly failure: Promise<never>;
  /** **致命行出现了**（resolve = 致命行原因 · **软信号**）。 */
  readonly fatalDetected: Promise<string>;
  /** **记一次硬失败**（只记第一次）。 */
  fail(reason: string): void;
  /** **把 stderr 喂进来**（**逐行**采集 · 命中致命行就**记下**并发软信号）。 */
  observeStderr(chunk: string): void;
  /** **已经记下的致命行原因**（`null` = 还没有）。 */
  fatalReason(): string | null;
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
  let resolveFatal: (reason: string) => void = () => {};
  let stderr = '';
  /** **已扫描过的字符数**（只扫「**完整的行**」· 跨 chunk 的半行**留着下次**）。 */
  let scanned = 0;
  let fatalReason: string | null = null;
  const failure = new Promise<never>((_resolve, reject) => {
    rejectFailure = reject;
  });
  // ⚠️ **未处理的 rejection** 会打断 Node 的退出 → 这里先挂一个空的 catch
  //   （真正的失败仍然由 `failure` 传给调用方）。
  failure.catch(() => undefined);
  const fatalDetected = new Promise<string>((resolve) => {
    resolveFatal = resolve;
  });
  const fail = (reason: string): void => {
    rejectFailure(new Error(`${reason}\nffmpeg stderr（尾部 800 字）：\n${stderr.slice(-800)}`));
  };
  return {
    failure,
    fatalDetected,
    fail,
    observeStderr(chunk: string): void {
      stderr += chunk;
      if (fatalReason !== null) return;
      // ⚠️ **只看「新增的完整行」**（审计 **CF2 · 行级锚定**）：
      //   致命行可能被拆在两个 chunk 里 → 半行**留到下次**再判。
      const lastBreak = stderr.lastIndexOf('\n');
      if (lastBreak < 0) return;
      const fresh = stderr.slice(scanned, lastBreak);
      scanned = lastBreak + 1;
      for (const line of fresh.split('\n')) {
        const reason = matchFatalStderrLine(line);
        if (reason === null) continue;
        fatalReason = reason;
        resolveFatal(reason);
        return;
      }
    },
    fatalReason: (): string | null => fatalReason,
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
 * → 现在**四路竞速**：`drain` 到了 / 硬失败信号响了 / **致命行出现了** / 背压超时。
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
  // ⚠️ **致命行是软信号**（审计 **CF2**）：它**中止**这一次的等待（不许往死管道里继续写），
  //   但**不抢裁决权**（最终由退出码定音）。
  const fatal = guard.fatalDetected.then((reason) => {
    throw new FatalStderrError(reason);
  });
  fatal.catch(() => undefined);
  await Promise.race([
    new Promise<void>((done) => {
      sink.once('drain', () => {
        done();
      });
    }),
    guard.failure,
    fatal,
    timeout,
  ]);
}