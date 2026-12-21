import { useEffect, useMemo, useRef, useState } from 'react'
import { Building2, BookOpen, CreditCard, Headphones, Landmark, ScrollText, UsersRound } from 'lucide-react'
import type { Campus, FlowEvent, Frame, Point, Run, Student } from './model'
import { mapColors, type ThemeId } from './theme'

const BUILDING_ICONS = {
  finance: Landmark, library: BookOpen, registrar: ScrollText,
  identity: CreditCard, affairs: UsersRound, helpdesk: Headphones,
}

const VIEW_TOP = 42
const VIEW_BOTTOM_MARGIN = 38

interface Props {
  campus: Campus
  theme: ThemeId
  run: Run
  frame: Frame
  time: number
  selectedStudent: string
  selectedOffice: string | null
  events: FlowEvent[]
  onStudent: (id: string) => void
  onOffice: (id: string) => void
}

function rounded(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  ctx.beginPath()
  ctx.roundRect(x, y, w, h, r)
}

function line(ctx: CanvasRenderingContext2D, positions: Point[], color: string, width: number) {
  if (!positions.length) return
  ctx.beginPath()
  ctx.moveTo(...positions[0])
  for (const point of positions.slice(1)) ctx.lineTo(...point)
  ctx.strokeStyle = color
  ctx.lineWidth = width
  ctx.stroke()
}

function backdrop(ctx: CanvasRenderingContext2D, campus: Campus, theme: Props["theme"]) {
  const {palette,offices,students}=mapColors(theme)
  const { width, height } = campus.map
  ctx.fillStyle = palette.ground
  ctx.fillRect(0, 0, width, height)

  const wash = ctx.createRadialGradient(455, 243, 55, 445, 277, 620)
  wash.addColorStop(0, palette.wash)
  wash.addColorStop(1, palette.edge)
  ctx.fillStyle = wash
  ctx.fillRect(0, 0, width, height)

  // Small surveying grid and landscape beds give the map a consistent scale.
  ctx.fillStyle = palette.grid
  for (let x = 24; x < width; x += 24) {
    for (let y = 20; y < height; y += 24) ctx.fillRect(x, y, 1.1, 1.1)
  }

  const grounds = [
    [92, 60, 258, 190], [369, 61, 224, 189], [632, 72, 228, 179],
    [94, 342, 255, 186], [361, 342, 229, 186], [626, 339, 241, 192],
  ]
  for (const [x, y, w, h] of grounds) {
    rounded(ctx, x, y, w, h, 18)
    ctx.fillStyle = palette.bed
    ctx.fill()
    ctx.strokeStyle = palette.bedEdge
    ctx.lineWidth = 1
    ctx.stroke()
  }

  ctx.lineCap = 'round'
  ctx.lineJoin = 'round'
  for (const [start, end] of campus.paths) {
    const path = [campus.nodes[start], campus.nodes[end]]
    line(ctx, path, palette.roadEdge, 34)
    line(ctx, path, palette.road, 27)
    ctx.setLineDash([4, 8])
    line(ctx, path, palette.roadMark, 1)
    ctx.setLineDash([])
  }

  // Plantings use fixed coordinates so zooming and replay do not shift map furniture.
  const treeRows = [
    [105, 139], [377, 626, 885], [73, 325, 597, 866],
  ]
  const treeY = [80, 220, 455]
  treeRows.forEach((row, index) => row.forEach((start, tree) => {
    const count = index === 0 ? 6 : 3
    for (let i = 0; i < count; i++) {
      const x = start + (index === 0 ? i * 15 : i * 4)
      const y = treeY[index] + (index === 0 ? Math.sin(i * 1.6 + tree) * 5 : (i - 1) * 18)
      const radius = 6 + (i + tree) % 4
      ctx.beginPath()
      ctx.arc(x + 2, y + 3, radius + 1, 0, Math.PI * 2)
      ctx.fillStyle = palette.treeShadow
      ctx.fill()
      ctx.beginPath()
      ctx.arc(x, y, radius, 0, Math.PI * 2)
      ctx.fillStyle = i % 2 ? palette.tree : palette.tree2
      ctx.fill()
      ctx.strokeStyle = palette.treeEdge
      ctx.lineWidth = 0.9
      ctx.stroke()
    }
  }))

  for (const office of campus.offices) {
    const [x, y, w, h] = office.building
    const accent = offices[office.color]
    const active = campus.workflow.includes(office.id)
    rounded(ctx, x + 5, y + 10, w, h, 9)
    ctx.fillStyle = palette.shadow
    ctx.fill()
    rounded(ctx, x, y, w, h, 8)
    ctx.fillStyle = active ? palette.roof : palette.neutralRoof
    ctx.fill()
    ctx.strokeStyle = active ? palette.roofEdge : palette.neutralEdge
    ctx.lineWidth = 1.2
    ctx.stroke()
    rounded(ctx, x + 7, y + 7, w - 14, h - 14, 5)
    ctx.strokeStyle = active ? palette.roofLine : palette.neutralLine
    ctx.stroke()
    const litY = office.direction < 0 ? y + h - 3 : y + 3
    ctx.globalAlpha = active ? 0.9 : 0.46
    line(ctx, [[x + 12, litY], [x + w - 12, litY]], accent, 2)
    ctx.globalAlpha = 1
    const [doorX, doorY] = campus.nodes[office.id]
    rounded(ctx, doorX - 18, doorY - 6, 36, 12, 3)
    ctx.fillStyle = active ? palette.door : palette.neutralDoor
    ctx.fill()
  }

  ctx.font = '600 10px Consolas, monospace'
  ctx.fillStyle = palette.label
  ctx.textAlign = 'center'
  ctx.fillText('WEST GATE', 66, 327)
  ctx.fillText('EAST GATE', 931, 327)
  ctx.textAlign = 'left'
  ctx.fillStyle = palette.compass
  ctx.fillText('N', 940, 76)
  line(ctx, [[944, 85], [944, 109]], palette.compass, 1.3)
  line(ctx, [[937, 94], [944, 85], [951, 94]], palette.compass, 1.3)
}

function pointOnPath(points: Point[], fraction: number): Point {
  const distances = points.slice(1).map((point, i) => Math.hypot(point[0] - points[i][0], point[1] - points[i][1]))
  let remaining = distances.reduce((a, b) => a + b, 0) * fraction
  for (let i = 0; i < distances.length; i++) {
    const distance = distances[i]
    if (remaining <= distance && distance > 0) {
      const [x, y] = points[i]
      return [x + (points[i + 1][0] - x) * remaining / distance, y + (points[i + 1][1] - y) * remaining / distance]
    }
    remaining -= distance
  }
  return points[points.length - 1]
}

function position(student: Student, next?: Student, fraction = 0): Point {
  const start: Point = [student.x, student.y]
  if (!next || fraction === 0) return start
  const end: Point = [next.x, next.y]
  if (student.state === 'walking' && student.revisions === next.revisions && student.office === next.office) {
    const leg = student.path
    const last = next.state === 'walking' ? next.waypoint : leg.length
    return pointOnPath([start, ...leg.slice(student.waypoint, last), end], fraction)
  }
  if (student.state === 'walking' && (next.office !== student.office || student.revisions !== next.revisions)) return start
  return pointOnPath([start, end], fraction)
}

export function CampusMap({ campus, theme, run, frame, time, selectedStudent, selectedOffice, events, onStudent, onOffice }: Props) {
  const mapHeight = campus.map.height - VIEW_TOP - VIEW_BOTTOM_MARGIN
  const [scale, setScale] = useState<'fit' | 'detail'>(() => {
    try { return localStorage.getItem('campusflow-map-scale') === 'fit' ? 'fit' : 'detail' }
    catch { return 'detail' }
  })
  const scrollRef = useRef<HTMLDivElement>(null)
  const [canPan, setCanPan] = useState(false)

  useEffect(() => {
    try { localStorage.setItem('campusflow-map-scale', scale) } catch { /* Private browsing */ }
    const surface = scrollRef.current
    if (!surface) return
    if (scale === 'fit') surface.scrollLeft = 0
    const update = () => setCanPan(surface.scrollWidth > surface.clientWidth + 1)
    const observer = new ResizeObserver(update)
    observer.observe(surface)
    if (surface.firstElementChild) observer.observe(surface.firstElementChild)
    update()
    return () => observer.disconnect()
  }, [scale])
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const dotsRef = useRef<{ id: string; point: Point }[]>([])

  const landscape = useMemo(() => {
    const canvas = document.createElement('canvas')
    canvas.width = campus.map.width * 2
    canvas.height = campus.map.height * 2
    const context = canvas.getContext('2d')
    if (context) {
      context.scale(2, 2)
      backdrop(context, campus, theme)
    }
    return canvas
  }, [campus, theme])

  useEffect(() => {
    const ctx = canvasRef.current?.getContext('2d')
    if (!ctx) return
    const {palette,offices,students}=mapColors(theme)
    ctx.setTransform(1, 0, 0, 1, 0, 0)
    ctx.drawImage(landscape, 0, -VIEW_TOP * 2)
    ctx.setTransform(2, 0, 0, 2, 0, -VIEW_TOP * 2)

    const following = frame.students.find(student => student.id === selectedStudent)
    for (const state of frame.offices) {
      if (!state.closed) continue
      const office = campus.offices.find(item => item.id === state.id)
      if (!office) continue
      const [x, y, width, height] = office.building
      rounded(ctx, x, y, width, height, 8)
      ctx.fillStyle = palette.closure
      ctx.fill()
      ctx.strokeStyle = palette.closureEdge
      ctx.lineWidth = 1.6
      ctx.stroke()
    }
    if (following?.state === 'walking' && !selectedOffice) {
      const revision = [...events].reverse().find(event => event.student === selectedStudent && event.kind === 'replanned')
      ctx.lineCap = 'round'
      ctx.setLineDash([7, 7])
      if (revision?.previous_path && revision.plan?.[following.approvals.length] === following.office) {
        line(ctx, revision.previous_path, palette.oldRoute, 2)
      }
      line(ctx, following.path, palette.route, 2.5)
      ctx.setLineDash([])
    }

    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    const fractional = reduced ? 0 : time - frame.t
    const next = new Map((run.frames[frame.t + 1]?.students ?? []).map(student => [student.id, student]))
    const dots: { id: string; point: Point }[] = []
    for (const student of frame.students) {
      const highlighted = student.id === selectedStudent && !selectedOffice
      if (student.state === 'complete' && !highlighted) continue
      const point = position(student, next.get(student.id), fractional)
      dots.push({ id: student.id, point })
      const [x, y] = point
      if (highlighted) {
        ctx.beginPath()
        ctx.arc(x, y, 12, 0, Math.PI * 2)
        ctx.fillStyle = palette.halo
        ctx.fill()
        ctx.strokeStyle = palette.haloEdge
        ctx.lineWidth = 1.2
        ctx.stroke()
      }
      ctx.beginPath()
      ctx.arc(x, y, highlighted ? 6 : 4.1, 0, Math.PI * 2)
      ctx.fillStyle = students[student.state]
      ctx.fill()
      ctx.strokeStyle = palette.dotEdge
      ctx.lineWidth = 1.3
      ctx.stroke()
    }
    dotsRef.current = dots

    if (!reduced && fractional < 0.9) {
      const offices = new Set(events.filter(event => event.t === frame.t &&
        (event.kind === 'queued' || event.kind === 'approved')).map(event => event.office))
      for (const id of offices) {
        if (!id) continue
        ctx.beginPath()
        ctx.arc(...campus.nodes[id], 12 + fractional * 20, 0, Math.PI * 2)
        ctx.globalAlpha = (0.9 - fractional) * 0.7
        ctx.strokeStyle = palette.pulse
        ctx.lineWidth = 1.8
        ctx.stroke()
        ctx.globalAlpha = 1
      }
    }
  }, [campus, theme, frame, landscape, run.frames, selectedStudent, selectedOffice, time, events])

  return (
    <div className="map-surface">
      <div className="map-toolbar">
        <span className="map-scale-hint">{canPan ? 'Scroll sideways to explore' : 'Campus plan · proportional scale'}</span>
        <div className="segmented" aria-label="Map scale">
          <button type="button" aria-pressed={scale === 'fit'} onClick={() => setScale('fit')}>Fit</button>
          <button type="button" aria-pressed={scale === 'detail'} onClick={() => setScale('detail')}>Detail</button>
        </div>
      </div>
      <div ref={scrollRef} className={`map-scroll map-scroll--${scale}`} tabIndex={canPan ? 0 : undefined} aria-label="Scrollable campus plan">
      <div className="map-viewport" style={{ aspectRatio: `${campus.map.width} / ${mapHeight}` }}>
      <canvas
        ref={canvasRef} width={campus.map.width * 2} height={mapHeight * 2}
        aria-label="Cedar Valley campus map showing walking, queued and served students"
        onClick={event => {
          const rect = event.currentTarget.getBoundingClientRect()
          const x = (event.clientX - rect.left) / rect.width * campus.map.width
          const y = VIEW_TOP + (event.clientY - rect.top) / rect.height * mapHeight
          const candidates = [...dotsRef.current].reverse()
          const nearest = candidates.find(dot => Math.hypot(dot.point[0] - x, dot.point[1] - y) <= 13)
          if (nearest) onStudent(nearest.id)
        }}
      />
      {campus.offices.map(office => {
        const Icon = BUILDING_ICONS[office.id as keyof typeof BUILDING_ICONS] ?? Building2
        const [x, y, w, h] = office.building
        const status = frame.offices.find(item => item.id === office.id)
        const included = campus.workflow.includes(office.id) || !!office.fulfills
        const heat = status?.closed ? ' map-office--closed' : status?.congested ? ' map-office--busy' : ''
        const backupReady = office.fulfills && (status?.queue.length || status?.serving.length || status?.served ||
          frame.offices.some(item => item.id === office.fulfills && item.closed))
        const label = status?.closed ? 'Closed' : office.fulfills && !backupReady ? 'Fee backup' :
          status?.extra_until ? `${status.queue.length} waiting · +1` : `${status?.queue.length ?? 0} waiting`
        return (
          <button
            key={office.id}
            className={`map-office map-office--${office.color}${selectedOffice === office.id ? ' map-office--selected' : ''}${heat}`}
            style={{ left: `${(x + w / 2) / campus.map.width * 100}%`, top: `${(y + h / 2 - VIEW_TOP) / mapHeight * 100}%`, width: `${w / campus.map.width * 100}%`, height: `${h / mapHeight * 100}%` }}
            aria-label={`Inspect ${office.name}`}
            aria-pressed={selectedOffice === office.id}
            onClick={() => onOffice(office.id)}
          >
            <Icon size={16} strokeWidth={1.7} aria-hidden="true" />
            <span>{office.name}</span>
            {included && <small>{label}</small>}
          </button>
        )
      })}
      </div>
      </div>
    </div>
  )
}
