/** Canvas helpers: logical size (CSS pixels, independent of device pixel
 *  ratio) and colours read from the active shadcn theme tokens. */
const token = (name) =>
  getComputedStyle(document.documentElement).getPropertyValue(name).trim();

export const cw = (canvas) => canvas._w ?? canvas.width;
export const ch = (canvas) => canvas._h ?? canvas.height;
export const ink = () => token("--foreground");
export const grid = () => token("--border");
export const surface = () => token("--card");
