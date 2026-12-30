import { expect, test } from 'vitest'
import { boxToScreen, cloudPath, pointToScreen, screenToPoint, type Box } from './geometry'

/** The transform PDF.js documents for each rotation of a 600 x 800 page. */
const viewport = (rotation: number, scale: number, viewBox = [0, 0, 600, 800]) => {
  const [x0, y0, x1, y1] = viewBox as [number, number, number, number]
  const point = (x: number, y: number) => {
    const [u, v] = [x - x0, y - y0]
    const [w, h] = [x1 - x0, y1 - y0]
    const [sx, sy] = { 0: [u, h - v], 90: [v, u], 180: [w - u, v], 270: [h - v, w - u] }[rotation] as [number, number]
    return [sx * scale, sy * scale]
  }
  return { viewBox, convertToViewportRectangle: ([a, b, c, d]: number[]) => [...point(a!, b!), ...point(c!, d!)] }
}
const box: Box = [100, 50, 200, 80]

test('places a box from the top left at any zoom', () => {
  expect(boxToScreen(box, viewport(0, 1))).toEqual({ x: 100, y: 50, width: 100, height: 30 })
  expect(boxToScreen(box, viewport(0, 1.5))).toEqual({ x: 150, y: 75, width: 150, height: 45 })
})
test('follows page rotation', () => {
  expect(boxToScreen(box, viewport(90, 1))).toEqual({ x: 720, y: 100, width: 30, height: 100 })
  expect(boxToScreen(box, viewport(180, 1))).toEqual({ x: 400, y: 720, width: 100, height: 30 })
  expect(boxToScreen(box, viewport(270, 1))).toEqual({ x: 50, y: 400, width: 30, height: 100 })
})
test('handles pages whose origin is not zero', () => {
  expect(boxToScreen(box, viewport(0, 1, [20, 30, 620, 830]))).toEqual({ x: 100, y: 50, width: 100, height: 30 })
})

test('a drawn point is stored where it was drawn', () => {
  const page = { ...viewport(0, 2), convertToPdfPoint: (x: number, y: number) => [x / 2, 800 - y / 2] }
  expect(screenToPoint(200, 100, page)).toEqual([100, 50])
  expect(pointToScreen(100, 50, page)).toEqual({ x: 200, y: 100 })
  expect(cloudPath({ x: 0, y: 0, width: 36, height: 18 }).match(/A /g)).toHaveLength(6)
})
