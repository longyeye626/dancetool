/**
 * **像素管道**（WebGL 的 RGBA → 视频要的行序 → base64）—— **纯函数**。
 *
 * ⚠️ **为什么要有「翻行」**：WebGL 的 `readPixels` 的原点在**左下角**
 *   → 行序是**自下而上**的；而 ffmpeg 的 `rawvideo` 要的是**自上而下**
 *   → 不翻 → **画面上下颠倒**（且**不报错**）。
 *
 * ⚠️ **为什么要有 base64**：像素要穿过 Playwright 的 `evaluate` 回到 Node
 *   → JSON 只能传文本 → 编码成 base64（**逐块**编码 → 不爆调用栈）。
 */

/** 一行的**字节数**（RGBA = 4 字节 / 像素）。 */
const BYTES_PER_PIXEL = 4;

/**
 * **把行序翻过来**（自下而上 → 自上而下）。
 *
 * ⚠️ **纯函数**：不改原缓冲 → 返回新的一份。
 *
 * @param pixels RGBA 字节（自下而上的行序）
 * @param width 宽（像素）
 * @param height 高（像素）
 * @returns 翻好的 RGBA 字节（自上而下）
 */
export function flipRowsVertically(
  pixels: Uint8Array,
  width: number,
  height: number,
): Uint8Array {
  const stride = width * BYTES_PER_PIXEL;
  if (stride <= 0 || height <= 0) return pixels.slice();
  const flipped = new Uint8Array(pixels.length);
  for (let row = 0; row < height; row += 1) {
    const source = (height - 1 - row) * stride;
    flipped.set(pixels.subarray(source, source + stride), row * stride);
  }
  return flipped;
}

/**
 * **把字节编码成 base64**（**逐块** → 不爆调用栈）。
 *
 * ⚠️ **为什么逐块**：`String.fromCharCode(...bytes)` 在 1920×1080（829 万字节）时
 *   **必然爆栈** → 必须分块。
 *
 * @param bytes 字节
 * @returns base64 文本
 */
export function toBase64(bytes: Uint8Array): string {
  const chunkSize = 0x8000;
  let binary = '';
  for (let offset = 0; offset < bytes.length; offset += chunkSize) {
    const chunk = bytes.subarray(offset, offset + chunkSize);
    binary += String.fromCharCode(...chunk);
  }
  return btoa(binary);
}