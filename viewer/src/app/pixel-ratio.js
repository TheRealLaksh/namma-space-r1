// How many device pixels to draw per CSS pixel. Splats are heavy on overdraw, so very large or very dense screens are
// capped by a pixel budget, but the picture never drops below one pixel per CSS pixel, which would look blurred.

const DESKTOP_BUDGET = 4.2e6; // about 1440p
const TOUCH_BUDGET = 2.2e6;

/**
 * @param {{dpr:number, width:number, height:number, coarse?:boolean}} screen CSS size, device pixel ratio, touch device
 * @returns {number} the ratio to give the renderer
 */
export function pickPixelRatio({ dpr, width, height, coarse = false }) {
  const fit = Math.sqrt((coarse ? TOUCH_BUDGET : DESKTOP_BUDGET) / Math.max(1, width * height));
  return Math.max(Math.min(dpr, 1), Math.min(dpr, 2, fit));
}
