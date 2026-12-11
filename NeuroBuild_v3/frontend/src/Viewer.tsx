import { useEffect, useId, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'
import * as THREE from 'three'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import { TransformControls } from 'three/addons/controls/TransformControls.js'
import './viewer.css'

export interface BimObject {
  id: string
  name: string
  kind: string
  x: number
  y: number
  z: number
  width: number
  depth: number
  height: number
  color: string
  rotation?: number
  movable?: boolean
  mesh?: { vertices: number[]; indices: number[] }
}

type View = '3d' | '2d'

interface ViewerProps {
  objects: BimObject[]
  selectedId: string | null
  onSelect: (id: string | null) => void
  onMove: (dx: number, dy: number) => void
  preview: boolean
  view: View
  onViewChange: (view: View) => void
  busy?: boolean
  moveDisabled?: boolean
  sceneKey?: string
}

type SceneInput = Pick<ViewerProps, 'objects' | 'selectedId' | 'busy' | 'moveDisabled' | 'sceneKey'> & {
  xray: boolean
}

function isWall(object: BimObject) {
  return object.kind.toLowerCase().includes('wall')
}

function isMovable(object: BimObject) {
  return object.movable ?? object.kind.toLowerCase().includes('furniture')
}

function makeSurface(object: BimObject) {
  let geometry: THREE.BufferGeometry
  if (object.mesh) {
    geometry = new THREE.BufferGeometry()
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(object.mesh.vertices, 3))
    geometry.setIndex(object.mesh.indices)
    geometry.computeVertexNormals()
  } else {
    const height = Math.max(object.height, 0.002)
    geometry = new THREE.BoxGeometry(Math.max(object.width, 0.002), Math.max(object.depth, 0.002), height)
    geometry.translate(0, 0, height / 2)
  }
  geometry.translate(0, 0, -object.height / 2)
  const body = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({ roughness: 0.86 }))
  body.castShadow = true
  body.receiveShadow = true
  const edges = new THREE.LineSegments(
    new THREE.EdgesGeometry(geometry, 28),
    new THREE.LineBasicMaterial({ transparent: true, color: '#152130' }),
  )
  const group = new THREE.Group()
  group.add(body, edges)
  return { group, body, edges, object }
}

function disposeSurface(surface: ReturnType<typeof makeSurface>) {
  surface.group.removeFromParent()
  surface.body.geometry.dispose()
  surface.body.material.dispose()
  surface.edges.geometry.dispose()
  surface.edges.material.dispose()
}

function createScene(
  host: HTMLDivElement,
  axes: HTMLDivElement,
  onSelect: ViewerProps['onSelect'],
  onMove: ViewerProps['onMove'],
) {
  const renderer = new THREE.WebGLRenderer({ antialias: true })
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.8))
  renderer.toneMapping = THREE.ACESFilmicToneMapping
  renderer.toneMappingExposure = 0.92
  renderer.shadowMap.enabled = true
  renderer.shadowMap.type = THREE.PCFSoftShadowMap
  const canvas = renderer.domElement
  canvas.setAttribute('aria-hidden', 'true')
  host.appendChild(canvas)

  const scene = new THREE.Scene()
  scene.background = new THREE.Color('#141e2d')
  const model = new THREE.Group()
  scene.add(model)

  const perspective = new THREE.PerspectiveCamera(42, 1, 0.01, 1000)
  perspective.up.set(0, 0, 1)
  const plan = new THREE.OrthographicCamera(-7, 7, 7, -7, 0.01, 1000)
  const orbit3d = new OrbitControls(perspective)
  const orbit2d = new OrbitControls(plan)
  for (const orbit of [orbit3d, orbit2d]) {
    orbit.enableDamping = true
    orbit.dampingFactor = 0.14
    orbit.minZoom = 0.12
    orbit.maxZoom = 24
    orbit.zoomToCursor = true
  }
  orbit3d.maxPolarAngle = Math.PI / 2 - 0.04
  orbit2d.enableRotate = false
  orbit2d.mouseButtons.LEFT = THREE.MOUSE.PAN
  orbit2d.touches.ONE = THREE.TOUCH.PAN

  const ambient = new THREE.HemisphereLight('#f5f8ff', '#526079', 2.15)
  ambient.position.set(0, 0, 1)
  const sun = new THREE.DirectionalLight('#fff2df', 2.4)
  sun.castShadow = true
  sun.shadow.mapSize.set(1024, 1024)
  sun.shadow.normalBias = 0.028
  sun.shadow.bias = -0.00025
  scene.add(ambient, sun, sun.target)

  const transform = new TransformControls(perspective, canvas)
  transform.showZ = false
  transform.setSize(0.75)
  transform.setSpace('world')
  scene.add(transform.getHelper())

  const surfaces = new Map<string, ReturnType<typeof makeSurface>>()
  const bounds = new THREE.Box3(new THREE.Vector3(-5, -5, 0), new THREE.Vector3(5, 5, 2))
  const fallbackBounds = bounds.clone()
  const dimensions = new THREE.Vector3()
  const center = new THREE.Vector3()
  const origin = new THREE.Vector3()
  const direction = new THREE.Vector3(0.95, -1.25, 1.36).normalize()
  const right = new THREE.Vector3().crossVectors(perspective.up, direction).normalize()
  const up = new THREE.Vector3().crossVectors(direction, right)
  const ray = new THREE.Raycaster()
  const pointer = new THREE.Vector2()
  const axisBasis = {
    x: new THREE.Vector3(1, 0, 0),
    y: new THREE.Vector3(0, 1, 0),
    z: new THREE.Vector3(0, 0, 1),
  }
  const cameraRotation = new THREE.Quaternion()
  const projectedAxis = new THREE.Vector3()
  let grid: THREE.GridHelper | undefined
  let input: SceneInput = { objects: [], selectedId: null, xray: true }
  let mode: View = '3d'
  let orbit = orbit3d
  let frame = 0
  let aspect = 1
  let gridUnit = 1
  let pressed: { x: number; y: number; id: number; gizmo: boolean; dragged: boolean } | undefined
  let dragStart: THREE.Vector3 | undefined
  orbit.connect(canvas)

  const camera = () => (mode === '3d' ? perspective : plan)

  function requestRender() {
    if (!frame) frame = requestAnimationFrame(render)
  }

  function render() {
    frame = 0
    orbit.update()
    const activeCamera = camera()
    renderer.render(scene, activeCamera)
    cameraRotation.copy(activeCamera.quaternion).invert()
    for (const [label, axis] of Object.entries(axisBasis)) {
      projectedAxis.copy(axis).applyQuaternion(cameraRotation)
      const x = projectedAxis.x
      const y = -projectedAxis.y
      axes.style.setProperty(`--nb-${label}-angle`, `${Math.atan2(y, x)}rad`)
      axes.style.setProperty(`--nb-${label}-length`, `${Math.hypot(x, y) * 17}px`)
      axes.style.setProperty(`--nb-${label}-x`, `${x * 23}px`)
      axes.style.setProperty(`--nb-${label}-y`, `${y * 23}px`)
    }
  }

  function scalePlan() {
    const halfHeight = Math.max(dimensions.y, dimensions.x / aspect, 4) * 0.62
    plan.left = -halfHeight * aspect
    plan.right = halfHeight * aspect
    plan.top = halfHeight
    plan.bottom = -halfHeight
    plan.updateProjectionMatrix()
  }

  function fit() {
    bounds.getCenter(center)
    bounds.getSize(dimensions)
    const span = Math.max(dimensions.length(), 4)
    const verticalTangent = Math.tan(THREE.MathUtils.degToRad(perspective.fov / 2))
    let distance = 2.5
    for (const x of [-dimensions.x / 2, dimensions.x / 2]) {
      for (const y of [-dimensions.y / 2, dimensions.y / 2]) {
        for (const z of [-dimensions.z / 2, dimensions.z / 2]) {
          const offset = new THREE.Vector3(x, y, z)
          const height = Math.abs(offset.dot(up)) / verticalTangent
          const width = Math.abs(offset.dot(right)) / (verticalTangent * aspect)
          distance = Math.max(distance, offset.dot(direction) + Math.max(height, width) * 1.2)
        }
      }
    }
    perspective.position.copy(center).addScaledVector(direction, distance)
    perspective.far = Math.max(1000, span * 200, distance * 10)
    perspective.updateProjectionMatrix()
    orbit3d.target.copy(center)
    orbit3d.minDistance = Math.min(0.4, span / 10)
    orbit3d.maxDistance = Math.max(span * 30, distance * 5)
    orbit3d.update()

    plan.position.copy(center).add(new THREE.Vector3(0, 0, span * 2))
    plan.zoom = 1
    plan.far = Math.max(1000, span * 8)
    scalePlan()
    orbit2d.target.copy(center)
    orbit2d.update()
    requestRender()
  }

  function refit() {
    bounds.setFromObject(model)
    if (bounds.isEmpty()) bounds.copy(fallbackBounds)
    bounds.getCenter(center)
    bounds.getSize(dimensions)
    updateGrid()
    fit()
  }

  function zoom(factor: number) {
    if (mode === '2d') {
      plan.zoom = THREE.MathUtils.clamp(plan.zoom * factor, orbit.minZoom, orbit.maxZoom)
      plan.updateProjectionMatrix()
    } else {
      const offset = perspective.position.clone().sub(orbit.target)
      const distance = THREE.MathUtils.clamp(offset.length() / factor, orbit.minDistance, orbit.maxDistance)
      perspective.position.copy(orbit.target).add(offset.setLength(distance))
    }
    requestRender()
  }

  function resize() {
    const { clientWidth: width, clientHeight: height } = host
    if (!width || !height) return
    aspect = width / height
    renderer.setSize(width, height)
    perspective.aspect = aspect
    perspective.updateProjectionMatrix()
    scalePlan()
    requestRender()
  }

  function setStyle() {
    for (const [id, surface] of surfaces) {
      const active = id === input.selectedId
      const translucent = !active && input.xray && mode === '3d' && isWall(surface.object)
      const material = surface.body.material
      material.color.set(active ? '#3ccfae' : surface.object.color)
      material.emissive.set(active ? '#147362' : '#000000')
      material.emissiveIntensity = active ? 0.35 : 0
      material.opacity = translucent ? 0.31 : 1
      material.transparent = translucent
      material.depthWrite = !translucent
      surface.body.castShadow = !translucent
      surface.edges.material.color.set(active ? '#9fffe7' : translucent ? '#9aaec2' : '#152130')
      surface.edges.material.opacity = active ? 1 : translucent ? 0.44 : 0.39
      surface.edges.material.depthWrite = false
    }
    const selected = input.selectedId ? surfaces.get(input.selectedId) : undefined
    if (selected && isMovable(selected.object) && !input.busy && !input.moveDisabled) {
      if (transform.object !== selected.group) transform.attach(selected.group)
    } else if (transform.object) {
      transform.detach()
    }
    requestRender()
  }

  function setView(view: View) {
    if (mode === view) return
    orbit.disconnect()
    mode = view
    orbit = mode === '3d' ? orbit3d : orbit2d
    orbit.connect(canvas)
    transform.camera = camera()
    setStyle()
  }

  function updateGrid() {
    const size = Math.max(dimensions.x, dimensions.y, 9)
    const extent = Math.ceil(size * 2.3)
    gridUnit = extent > 100 ? 10 ** Math.ceil(Math.log10(extent / 100)) : 1
    const divisions = Math.ceil(extent / gridUnit / 2) * 2
    if (grid) {
      grid.removeFromParent()
      grid.dispose()
    }
    grid = new THREE.GridHelper(divisions * gridUnit, divisions, '#52647a', '#2b3a50')
    grid.rotation.x = Math.PI / 2
    grid.position.set(
      Math.round(center.x / gridUnit) * gridUnit,
      Math.round(center.y / gridUnit) * gridUnit,
      bounds.min.z - 0.012,
    )
    scene.add(grid)
    const shadowSize = Math.max(size * 0.85, 5)
    sun.position.copy(center).add(new THREE.Vector3(-size * 0.6, -size * 0.45, size))
    sun.target.position.copy(center)
    const shadow = sun.shadow.camera
    shadow.left = -shadowSize
    shadow.right = shadowSize
    shadow.top = shadowSize
    shadow.bottom = -shadowSize
    shadow.far = size * 5
    shadow.updateProjectionMatrix()
  }

  function update(next: SceneInput) {
    const objectsChanged = input.objects !== next.objects
    const changedScene = input.sceneKey !== next.sceneKey || (
      objectsChanged && !next.objects.some((object) => surfaces.has(object.id))
    )
    input = next
    if (objectsChanged) {
      if (changedScene && next.objects[0]) {
        const first = next.objects[0]
        origin.set(Math.round(first.x), Math.round(first.y), Math.round(first.z))
        model.position.copy(origin).negate()
      }
      const ids = new Set(next.objects.map((object) => object.id))
      for (const [id, surface] of surfaces) {
        if (ids.has(id)) continue
        disposeSurface(surface)
        surfaces.delete(id)
      }
      for (const object of next.objects) {
        let surface = surfaces.get(object.id)
        if (!surface || surface.object.mesh !== object.mesh || surface.object.width !== object.width ||
          surface.object.depth !== object.depth || surface.object.height !== object.height) {
          if (surface) disposeSurface(surface)
          surface = makeSurface(object)
          model.add(surface.group)
          surfaces.set(object.id, surface)
        }
        surface.object = object
        surface.body.userData.bimId = object.id
        surface.group.position.set(object.x, object.y, object.z + object.height / 2)
        surface.group.rotation.z = object.rotation ?? 0
      }
    }
    if (changedScene || !grid) refit()
    setStyle()
    return gridUnit
  }

  function pointerDown(event: PointerEvent) {
    if (event.button !== 0 || !event.isPrimary) return
    host.focus({ preventScroll: true })
    pressed = {
      x: event.clientX, y: event.clientY, id: event.pointerId, gizmo: transform.dragging, dragged: false,
    }
  }

  function pointerMove(event: PointerEvent) {
    if (pressed?.id === event.pointerId && Math.hypot(event.clientX - pressed.x, event.clientY - pressed.y) > 5) {
      pressed.dragged = true
    }
  }

  function pointerUp(event: PointerEvent) {
    if (pressed?.id !== event.pointerId) return
    const { gizmo, dragged } = pressed
    pressed = undefined
    if (gizmo || dragged || input.busy) return
    const rect = canvas.getBoundingClientRect()
    pointer.set((event.clientX - rect.left) / rect.width * 2 - 1, -(event.clientY - rect.top) / rect.height * 2 + 1)
    ray.setFromCamera(pointer, camera())
    const hits = ray.intersectObjects(Array.from(surfaces.values(), (surface) => surface.body), false)
    const hit = hits.find(({ object }) => !(object as THREE.Mesh<THREE.BufferGeometry, THREE.MeshStandardMaterial>).material.transparent)
      ?? hits[0]
    onSelect(hit?.object.userData.bimId ?? null)
  }

  function cancelPointer() {
    pressed = undefined
    const target = transform.object
    if (target && dragStart) {
      target.position.copy(dragStart)
      dragStart = undefined
      transform.pointerUp(null)
      requestRender()
    }
  }

  orbit3d.addEventListener('change', requestRender)
  orbit2d.addEventListener('change', requestRender)
  transform.addEventListener('change', requestRender)
  transform.addEventListener('dragging-changed', () => { orbit.enabled = !transform.dragging })
  transform.addEventListener('mouseDown', () => { dragStart = transform.object?.position.clone() })
  transform.addEventListener('mouseUp', () => {
    const target = transform.object
    const start = dragStart
    dragStart = undefined
    if (!target || !start) return
    const dx = Math.round((target.position.x - start.x) * 1000) / 1000
    const dy = Math.round((target.position.y - start.y) * 1000) / 1000
    target.position.copy(start)
    if ((dx || dy) && !input.busy && !input.moveDisabled) onMove(dx, dy)
  })
  canvas.addEventListener('pointerdown', pointerDown)
  canvas.addEventListener('pointermove', pointerMove)
  canvas.addEventListener('pointerup', pointerUp)
  canvas.addEventListener('pointercancel', cancelPointer)
  const resizeObserver = new ResizeObserver(resize)
  resizeObserver.observe(host)
  resize()

  function dispose() {
    cancelAnimationFrame(frame)
    resizeObserver.disconnect()
    canvas.removeEventListener('pointerdown', pointerDown)
    canvas.removeEventListener('pointermove', pointerMove)
    canvas.removeEventListener('pointerup', pointerUp)
    canvas.removeEventListener('pointercancel', cancelPointer)
    if (orbit3d.domElement) orbit3d.dispose()
    if (orbit2d.domElement) orbit2d.dispose()
    transform.dispose()
    grid?.dispose()
    for (const surface of surfaces.values()) disposeSurface(surface)
    sun.shadow.dispose()
    renderer.dispose()
    canvas.remove()
  }

  return { dispose, fit: refit, setView, update, zoom }
}

export function Viewer(props: ViewerProps) {
  const { objects, selectedId, onSelect, onMove, preview, view, onViewChange, busy, moveDisabled, sceneKey } = props
  const stage = useRef<HTMLDivElement>(null)
  const axes = useRef<HTMLDivElement>(null)
  const scene = useRef<ReturnType<typeof createScene> | null>(null)
  const handlers = useRef({ onSelect, onMove })
  const [available, setAvailable] = useState(true)
  const [xray, setXray] = useState(true)
  const [gridUnit, setGridUnit] = useState(1)
  const selected = objects.find((object) => object.id === selectedId)
  const instructionsId = useId()

  useEffect(() => { handlers.current = { onSelect, onMove } }, [onSelect, onMove])

  useEffect(() => {
    if (!stage.current || !axes.current) return
    try {
      const drawing = createScene(stage.current, axes.current, (id) => handlers.current.onSelect(id), (x, y) => handlers.current.onMove(x, y))
      scene.current = drawing
      return () => {
        drawing.dispose()
        scene.current = null
      }
    } catch (error) {
      console.error('NeuroBuild WebGL:', error)
      setAvailable(false)
    }
  }, [])

  useEffect(() => { scene.current?.setView(view) }, [view])

  useEffect(() => {
    const unit = scene.current?.update({ objects, selectedId, busy, moveDisabled, sceneKey, xray })
    if (unit) setGridUnit(unit)
  }, [objects, selectedId, busy, moveDisabled, sceneKey, xray])

  function handleKeys(event: KeyboardEvent<HTMLDivElement>) {
    if (busy || moveDisabled || !selected || !isMovable(selected) || event.altKey || event.ctrlKey || event.metaKey) return
    const directions: Record<string, [number, number]> = {
      ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1],
    }
    const delta = directions[event.key]
    if (!delta) return
    event.preventDefault()
    if (event.repeat) return
    const step = event.shiftKey ? 0.5 : 0.1
    onMove(delta[0] * step, delta[1] * step)
  }

  return (
    <section className="nb-viewer" aria-label="BIM 도면 뷰어">
      <div className="nb-viewer-bar">
        <div className="nb-viewer-title"><span className="nb-viewer-mark" aria-hidden="true" />도면 뷰어</div>
        <div className="nb-viewer-modes" role="group" aria-label="도면 보기 방식">
          <button type="button" aria-pressed={view === '3d'} onClick={() => onViewChange('3d')}>3D</button>
          <button type="button" aria-pressed={view === '2d'} onClick={() => onViewChange('2d')}>평면</button>
        </div>
      </div>
      <div className="nb-viewer-stage">
        <div
          className="nb-viewer-canvas"
          ref={stage}
          tabIndex={available ? 0 : undefined}
          aria-label="도면 탐색 영역"
          aria-describedby={instructionsId}
          onKeyDown={handleKeys}
        />
        {!available && <div className="nb-viewer-message" role="status">WebGL 2를 사용할 수 없습니다. 브라우저의 그래픽 가속을 확인해 주세요.</div>}
        {available && objects.length === 0 && <div className="nb-viewer-message">표시할 도면 객체가 없습니다.</div>}
        {preview && <div className="nb-viewer-preview" role="status">변경 미리보기</div>}
        <div className="nb-viewer-grid" aria-hidden="true">{view === '3d' ? '투시' : '평면'}<span />격자 {gridUnit} m</div>
        <div className="nb-viewer-tools" role="group" aria-label="카메라와 벽체 도구">
          {view === '3d' && <button type="button" aria-label="벽체 투명 보기" aria-pressed={xray} disabled={!available} onClick={() => setXray(!xray)} title="벽체 투명 보기" className="nb-viewer-xray">벽체</button>}
          <button type="button" aria-label="확대" title="확대" disabled={!available} onClick={() => scene.current?.zoom(1.25)}>+</button>
          <button type="button" aria-label="축소" title="축소" disabled={!available} onClick={() => scene.current?.zoom(0.8)}>−</button>
          <button type="button" aria-label="도면 전체 맞춤" title="도면 전체 맞춤" disabled={!available} onClick={() => scene.current?.fit()}>⌗</button>
        </div>
        <div className="nb-viewer-axes" aria-hidden="true" ref={axes}>
          <span className="nb-axis-x"><i /><b>X</b></span>
          <span className="nb-axis-y"><i /><b>Y</b></span>
          {view === '3d' && <span className="nb-axis-z"><i /><b>Z</b></span>}
        </div>
      </div>
      <div className="nb-viewer-footer">
        <p id={instructionsId}>{selected && isMovable(selected) && !moveDisabled
          ? '축 드래그 · 방향키 0.1 m · Shift + 방향키 0.5 m'
          : view === '3d' ? '왼쪽 드래그 회전 · 오른쪽 드래그 이동 · 휠 확대/축소' : '드래그 이동 · 휠 확대/축소'}</p>
        <select aria-label="도면 객체 선택" value={selected?.id ?? ''} disabled={busy || !objects.length} onChange={(event) => {
          onSelect(event.target.value || null)
          stage.current?.focus({ preventScroll: true })
        }}>
          <option value="">객체 선택</option>
          {objects.map((object) => <option value={object.id} key={object.id}>{object.name}</option>)}
        </select>
      </div>
    </section>
  )
}

export default Viewer
