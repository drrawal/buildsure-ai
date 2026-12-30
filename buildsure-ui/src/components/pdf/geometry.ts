/** [x0, top, x1, bottom] in PDF points on the unrotated page, origin at the top left. */
export type Box = readonly [number, number, number, number]

interface Viewport {
  viewBox: number[]
  convertToViewportRectangle(rect: number[]): number[]
}
interface PointViewport extends Viewport {
  convertToPdfPoint(x: number, y: number): number[]
}

/** Converts a stored box to screen pixels. The viewport applies zoom and page rotation. */
export function boxToScreen(box: Box, viewport: Viewport) {
  const [left = 0, , , top = 0] = viewport.viewBox
  const [x0, y0, x1, y1] = viewport.convertToViewportRectangle([left + box[0], top - box[3], left + box[2], top - box[1]]) as [number, number, number, number]
  return { x: Math.min(x0, x1), y: Math.min(y0, y1), width: Math.abs(x1 - x0), height: Math.abs(y1 - y0) }
}

/** One stored point in screen pixels. */
export function pointToScreen(x: number, y: number, viewport: Viewport) {
  const spot = boxToScreen([x, y, x, y], viewport)
  return { x: spot.x, y: spot.y }
}

/** A place on the screen as a stored point, the reverse of `pointToScreen`. */
export function screenToPoint(x: number, y: number, viewport: PointViewport): [number, number] {
  const [left = 0, , , top = 0] = viewport.viewBox
  const [px = 0, py = 0] = viewport.convertToPdfPoint(x, y)
  return [px - left, top - py]
}

/** The outline of a revision cloud around a box on the screen. */
export function cloudPath({ x, y, width, height }: { x: number; y: number; width: number; height: number }) {
  const corners = [[x, y], [x + width, y], [x + width, y + height], [x, y + height], [x, y]] as const
  let path = `M ${x} ${y}`
  corners.slice(1).forEach(([toX, toY], side) => {
    const [fromX, fromY] = corners[side] ?? [x, y]
    const length = Math.hypot(toX - fromX, toY - fromY)
    const bumps = Math.max(1, Math.round(length / 18))
    for (let n = 1; n <= bumps; n++) {
      const r = length / bumps / 2
      path += ` A ${r} ${r} 0 0 1 ${fromX + ((toX - fromX) * n) / bumps} ${fromY + ((toY - fromY) * n) / bumps}`
    }
  })
  return `${path} Z`
}
