// 相机约定探针：问**玩家自己的相机代码**要 `front` 档的机位（世界坐标，米）。
//
// 用途：守门断言 ⑥-a 的**渲染侧**那一段 —— 「世界 +X 落在画面右侧」这件事
// 是**渲染器的事实**，自己重算一遍 = 「用同一个式子自证」→ 这里直接问
// `packages/material/src/player/camera.ts` 的 `resolveCameraPose`。
//
// ⚠️ **不传 --experimental-strip-types**：node ≥ 22.18 默认开启类型剥离（第五十轮 AW3）。
// 用法：node --import <register-hooks.mjs> <本文件>
// 输出：一行 JSON（`{ position, target, up }`）。
import { resolveCameraPose } from '../../../../packages/material/src/player/camera.ts';

// ⚠️ `front` 档**不读**素材（只有 `follow` 档才读主体轨）→ 传一个空的运行时素材即可。
const pose = resolveCameraPose('front', { tracks: [] }, 0, 0.85);

process.stdout.write(
  JSON.stringify({
    mode: pose.mode,
    position: pose.position,
    target: pose.target,
    up: pose.up,
  }),
);
