/** Interactive orthographic view of the saved unit cell and fractional sites. */
import React, { useEffect, useId, useMemo, useRef, useState } from 'react'
import type { KeyboardEvent, PointerEvent } from 'react'

type Vector = readonly [number, number, number]
type Frame = 'final' | 'initial'
type Site = { position: Vector; label: string; index: number }
type Scene = { corners: Vector[]; sites: Site[]; colors: Map<string, string>; lengths: Vector }
type Camera = { yaw: number; pitch: number; zoom: number }

const copy = {
  en: {
    final: 'Final structure',
    initial: 'Initial structure',
    missing: 'Structure not saved',
    unavailable: 'The structure viewer is unavailable. Structure fields are shown below.',
    help: 'Drag or use the arrow keys to rotate. Scroll while focused or use the buttons to zoom.',
    zoomIn: 'Zoom in',
    zoomOut: 'Zoom out',
    reset: 'Reset view',
  },
  zh: {
    final: '末帧结构',
    initial: '起始结构',
    missing: '结构未保存',
    unavailable: '结构查看器不可用。可在下方查看结构字段',
    help: '拖动或按方向键旋转。聚焦后滚动，或使用按钮缩放',
    zoomIn: '放大',
    zoomOut: '缩小',
    reset: '重置视角',
  },
} satisfies Record<'en' | 'zh', Record<string, string>>

const colors = ['#087dbe', '#a95314', '#17805f', '#8a57ac', '#b44561', '#317b87', '#90721b']
const initialCamera: Camera = { yaw: -0.62, pitch: 0.45, zoom: 1 }
const minZoom = 0.5
const maxZoom = 3
const width = 640
const height = 420

function object(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {}
}

function vector(value: unknown): value is Vector {
  return Array.isArray(value) && value.length === 3 && value.every(Number.isFinite)
}

function toCartesian([x, y, z]: Vector, a: Vector, b: Vector, c: Vector): Vector {
  return [
    x * a[0] + y * b[0] + z * c[0],
    x * a[1] + y * b[1] + z * c[1],
    x * a[2] + y * b[2] + z * c[2],
  ]
}

function sceneFor(structure: unknown): Scene | undefined {
  const data = object(structure)
  const cell = object(data.lattice).matrix
  if (!Array.isArray(cell) || cell.length !== 3 || !Array.isArray(data.sites) || data.sites.length === 0) return
  const [a, b, c] = cell
  if (!vector(a) || !vector(b) || !vector(c)) return
  const lengths: Vector = [Math.hypot(...a), Math.hypot(...b), Math.hypot(...c)]
  if (lengths.some(length => !Number.isFinite(length) || length === 0)) return

  const corners = Array.from({ length: 8 }, (_, i) => toCartesian([i & 1, (i >> 1) & 1, (i >> 2) & 1], a, b, c))
  const sites: Site[] = []
  const palette = new Map<string, string>()
  for (const [index, entry] of data.sites.entries()) {
    const site = object(entry)
    if (!vector(site.abc)) return
    const species = Array.isArray(site.species) ? site.species.flatMap(value => {
      const { element } = object(value)
      return typeof element === 'string' && element.length > 0 ? [element] : []
    }) : []
    const label = species.join('/') || (typeof site.label === 'string' ? site.label : '')
    if (label.length === 0) return
    if (!palette.has(label)) palette.set(label, colors[palette.size % colors.length]!)
    sites.push({ position: toCartesian(site.abc, a, b, c), label, index })
  }

  const center = toCartesian([0.5, 0.5, 0.5], a, b, c)
  const distance = ([x, y, z]: Vector) => Math.hypot(x - center[0], y - center[1], z - center[2])
  let radius = 0
  for (const corner of corners) radius = Math.max(radius, distance(corner))
  for (const { position } of sites) radius = Math.max(radius, distance(position))
  if (!Number.isFinite(radius) || radius === 0) return
  const normalize = ([x, y, z]: Vector): Vector => [
    (x - center[0]) / radius,
    (y - center[1]) / radius,
    (z - center[2]) / radius,
  ]
  return {
    corners: corners.map(normalize),
    sites: sites.map(site => ({ ...site, position: normalize(site.position) })),
    colors: palette,
    lengths,
  }
}

function draw(context: CanvasRenderingContext2D, scene: Scene, camera: Camera) {
  const cy = Math.cos(camera.yaw), sy = Math.sin(camera.yaw)
  const cp = Math.cos(camera.pitch), sp = Math.sin(camera.pitch)
  const scale = height * 0.4 * camera.zoom
  const project = ([x, y, z]: Vector): Vector => {
    const depth = -sy * x + cy * z
    return [
      width / 2 + (cy * x + sy * z) * scale,
      height / 2 - (cp * y - sp * depth) * scale,
      sp * y + cp * depth,
    ]
  }

  context.clearRect(0, 0, width, height)
  context.beginPath()
  context.strokeStyle = '#66758a'
  context.lineWidth = 2
  const corners = scene.corners.map(project)
  for (const [i, [x, y]] of corners.entries()) {
    for (const bit of [1, 2, 4]) {
      if ((i & bit) !== 0) continue
      const [endX, endY] = corners[i | bit]!
      context.moveTo(x, y)
      context.lineTo(endX, endY)
    }
  }
  context.stroke()

  const positions = scene.sites.map(site => ({ ...site, point: project(site.position) }))
  positions.sort((a, b) => a.point[2] - b.point[2] || a.index - b.index)
  const radius = 11 * Math.sqrt(camera.zoom)
  context.font = '20px system-ui, sans-serif'
  context.textBaseline = 'middle'
  for (const { point: [x, y], label } of positions) {
    context.beginPath()
    context.arc(x, y, radius, 0, 2 * Math.PI)
    context.fillStyle = scene.colors.get(label)!
    context.fill()
    context.lineWidth = 2
    context.strokeStyle = '#fff'
    context.stroke()
    context.lineWidth = 4
    context.strokeText(label, x + radius + 5, y)
    context.fillStyle = '#172032'
    context.fillText(label, x + radius + 5, y)
  }
}

function zoom(camera: Camera, factor: number): Camera {
  const next = Math.min(maxZoom, Math.max(minZoom, camera.zoom * factor))
  return next === camera.zoom ? camera : { ...camera, zoom: next }
}

function rotate(camera: Camera, x: number, y: number): Camera {
  return { ...camera, yaw: (camera.yaw + x) % (2 * Math.PI), pitch: (camera.pitch + y) % (2 * Math.PI) }
}

/**
 * Show one saved structure. An unavailable canvas or invalid geometry leaves scientific fields to the owning detail.
 * @param props - persisted structure, its frame, and the active client locale.
 * @returns an independently controlled viewer or its local status.
 */
export function StructureViewer({ structure, frame, locale }: { structure: unknown; frame: Frame; locale: string }) {
  const text = locale.startsWith('zh') ? copy.zh : copy.en
  const titleId = useId()
  const helpId = useId()
  const scene = useMemo(() => sceneFor(structure), [structure])
  const [camera, setCamera] = useState(initialCamera)
  const [unavailable, setUnavailable] = useState(false)
  const canvas = useRef<HTMLCanvasElement>(null)
  const context = useRef<CanvasRenderingContext2D>()
  const drag = useRef<{ id: number; x: number; y: number }>()

  useEffect(() => {
    const element = canvas.current
    if (element === null) return
    const painter = element.getContext('2d')
    if (painter === null) {
      setUnavailable(true)
      return
    }
    context.current = painter
    const onLost = () => setUnavailable(true)
    const onWheel = (event: WheelEvent) => {
      if (event.ctrlKey || element.ownerDocument.activeElement !== element || event.deltaY === 0) return
      event.preventDefault()
      setCamera(previous => zoom(previous, event.deltaY < 0 ? 1.14 : 1 / 1.14))
    }
    element.addEventListener('contextlost', onLost)
    element.addEventListener('wheel', onWheel, { passive: false })
    return () => {
      element.removeEventListener('contextlost', onLost)
      element.removeEventListener('wheel', onWheel)
      context.current = undefined
    }
  }, [scene, unavailable])

  useEffect(() => {
    if (context.current !== undefined && scene !== undefined) draw(context.current, scene, camera)
  }, [scene, camera])

  function startDrag(event: PointerEvent<HTMLCanvasElement>) {
    if (event.button !== 0 || drag.current !== undefined) return
    event.currentTarget.focus({ preventScroll: true })
    event.currentTarget.setPointerCapture(event.pointerId)
    drag.current = { id: event.pointerId, x: event.clientX, y: event.clientY }
  }

  function moveDrag(event: PointerEvent<HTMLCanvasElement>) {
    const tracking = drag.current
    if (tracking?.id !== event.pointerId) return
    const x = event.clientX - tracking.x, y = event.clientY - tracking.y
    tracking.x = event.clientX
    tracking.y = event.clientY
    setCamera(previous => rotate(previous, x * 0.012, y * 0.012))
  }

  function stopDrag(event: PointerEvent<HTMLCanvasElement>) {
    if (drag.current?.id === event.pointerId) drag.current = undefined
  }

  function onKeyDown(event: KeyboardEvent<HTMLCanvasElement>) {
    const step = 0.15
    switch (event.key) {
      case 'ArrowLeft': setCamera(previous => rotate(previous, -step, 0)); break
      case 'ArrowRight': setCamera(previous => rotate(previous, step, 0)); break
      case 'ArrowUp': setCamera(previous => rotate(previous, 0, -step)); break
      case 'ArrowDown': setCamera(previous => rotate(previous, 0, step)); break
      case '+':
      case '=': setCamera(previous => zoom(previous, 1.2)); break
      case '-': setCamera(previous => zoom(previous, 1 / 1.2)); break
      case 'Home': setCamera(initialCamera); break
      default: return
    }
    event.preventDefault()
  }

  return <figure aria-labelledby={titleId} data-aidb-structure={frame} style={{ flex: '1 1 16rem', minWidth: 0, maxWidth: '23rem', margin: 0 }}>
    <figcaption id={titleId}><strong>{text[frame]}</strong></figcaption>
    {structure == null ? <p>{text.missing}</p> : scene === undefined || unavailable
      ? <p role="status">{text.unavailable}</p>
      : <>
        <canvas ref={canvas} width={width} height={height} role="img" tabIndex={0}
          aria-labelledby={titleId} aria-describedby={helpId}
          onPointerDown={startDrag} onPointerMove={moveDrag} onPointerUp={stopDrag}
          onPointerCancel={stopDrag} onLostPointerCapture={stopDrag} onKeyDown={onKeyDown}
          style={{
            display: 'block', width: '100%', height: 'auto', boxSizing: 'border-box', touchAction: 'none',
            cursor: 'grab', border: '1px solid var(--dsw-alias-border-l2, #788595)', borderRadius: 8,
            background: 'var(--dsw-alias-card-tile-fill, #f8fafc)',
          }}
        />
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.25rem 0.75rem', marginBlock: '0.375rem' }}>
          {[...scene.colors].map(([label, color]) => <span key={label}>
            <span aria-hidden="true" style={{ color }}>● </span>{label}
          </span>)}
          <span>{scene.lengths.map(length => length.toFixed(3)).join(' × ')} Å</span>
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.375rem' }}>
          <button type="button" disabled={camera.zoom === minZoom}
            onClick={() => setCamera(previous => zoom(previous, 1 / 1.2))}>{text.zoomOut}</button>
          <button type="button" disabled={camera.zoom === maxZoom}
            onClick={() => setCamera(previous => zoom(previous, 1.2))}>{text.zoomIn}</button>
          <button type="button" onClick={() => setCamera(initialCamera)}>{text.reset}</button>
        </div>
        <small id={helpId} style={{ display: 'block', marginTop: '0.375rem' }}>{text.help}</small>
      </>}
  </figure>
}
