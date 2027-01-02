/**
 * **读包**（产品端 · 宿主侧）。
 *
 * ⚠️ **必须走 `readMaterial`（`@material/material/core/model`）**：那是**共享层**的读包路径
 *   （版本分派 + 12 条硬校验 + 轨长校验）—— 产品端**不得**自己解析包
 *   （否则「产品端与工具端各认一份包」→ 渲出来的东西对不上，且**不报错**）。
 *
 * ⚠️ **读包路径不含 ajv**（审计 X6 / Y2）→ ajv 不进移动端 bundle。
 *
 * ⚠️ **v1 不做 CDN**（`AGENTS.md` R21 · 公网后端须单独立项）→ 这里读的是**同源的本地素材目录**。
 */
import { readMaterial, type Material } from '@material/material/core/model';

/**
 * 从**未经信任**的包 JSON 里取出运动数据的相对路径（去重、保序）。
 *
 * @param pkg 包 JSON（未经信任）
 * @returns 相对路径列表
 */
export function collectMotionPaths(pkg: unknown): string[] {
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
 * 读一个素材包。
 *
 * @param base 素材根路径（如 `/materials`）
 * @param id 素材目录名（如 `v1-minimal`）
 * @returns 运行时素材包（读包路径的产物）
 * @throws {Error} 包读不到 / 运动数据读不到 / 包本身非法（共享层的硬校验会抛）
 */
export async function loadMaterialPackage(base: string, id: string): Promise<Material> {
  const root = `${base.replace(/\/$/, '')}/${id}`;
  const response = await fetch(`${root}/package.json`);
  if (!response.ok) {
    throw new Error(`读不到素材包：${root}/package.json（HTTP ${response.status}）`);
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
