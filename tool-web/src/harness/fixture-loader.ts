/**
 * **渲染页的 fixture 加载** —— 从**静态服务**上取 `package.json` 与运动二进制。
 *
 * ⚠️ **必须走 `readMaterial`（`@material/material/core/model`）**：那是**共享层**的读包路径
 *   （版本分派 + 12 条硬校验 + 轨长校验）—— 渲染页**不得**自己解析包
 *   （否则「渲染页与工具端各认一份包」→ 基线守住的是**假数据**）。
 *
 * ⚠️ **运动二进制的键 = 包内相对路径**（如 `motion/solo.bin`）—— 与写包侧一致。
 */
import { readMaterial, type Material } from '@material/material/core/model';

/**
 * 从**未经信任**的包 JSON 里取出运动数据的相对路径（去重、保序）。
 *
 * @param pkg 包 JSON（未经信任）
 * @returns 相对路径列表
 */
function collectMotionPaths(pkg: unknown): string[] {
  const paths: string[] = [];
  if (typeof pkg !== 'object' || pkg === null) return paths;
  const choreo = (pkg as { choreo?: unknown }).choreo;
  if (typeof choreo !== 'object' || choreo === null) return paths;
  const tracks = (choreo as { tracks?: unknown }).tracks;
  if (!Array.isArray(tracks)) return paths;
  for (const track of tracks) {
    if (typeof track !== 'object' || track === null) continue;
    const data = (track as { data?: unknown }).data;
    if (typeof data !== 'string' || data === '') continue;
    if (!paths.includes(data)) paths.push(data);
  }
  return paths;
}

/**
 * 加载一个 fixture。
 *
 * @param fixture fixture 名（目录名）
 * @param base 静态服务的基址（默认 `/fixtures`）
 * @returns 运行时素材包
 */
export async function loadFixture(fixture: string, base = '/fixtures'): Promise<Material> {
  const root = `${base}/${fixture}`;
  const response = await fetch(`${root}/package.json`);
  if (!response.ok) {
    throw new Error(`读不到 fixture 包：${root}/package.json（HTTP ${response.status}）`);
  }
  const pkg: unknown = await response.json();

  const motion: Record<string, ArrayBuffer> = {};
  for (const path of collectMotionPaths(pkg)) {
    const binResponse = await fetch(`${root}/${path}`);
    if (!binResponse.ok) {
      throw new Error(`读不到运动数据：${root}/${path}（HTTP ${binResponse.status}）`);
    }
    motion[path] = await binResponse.arrayBuffer();
  }

  return readMaterial(pkg, motion);
}
