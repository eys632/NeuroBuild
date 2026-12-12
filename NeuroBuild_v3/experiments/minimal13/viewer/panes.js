import {
  Box3, BufferGeometry, Color, DirectionalLight, EdgesGeometry, Float32BufferAttribute,
  Group, HemisphereLight, LineBasicMaterial, LineSegments, Mesh, MeshStandardMaterial,
  OrthographicCamera, Scene, Vector3, WebGLRenderer,
} from 'three'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'

const palette = {
  floor:'#e6edf1', wall:'#adc0cf', furniture:'#617e98', other:'#7b95aa',
  selected:'#4b80da', added:'#16a994', changed:'#fb963e',
}

function makeItem(item, selected) {
  const status = item.change || (selected.includes(item.id) && 'selected') || item.kind
  const geometry = new BufferGeometry()
  geometry.setAttribute('position', new Float32BufferAttribute(item.vertices,3))
  geometry.setIndex(item.indices)
  geometry.computeVertexNormals()
  const solid = new Mesh(geometry, new MeshStandardMaterial({
    color:palette[status], flatShading:true, roughness:.94,
    polygonOffset:true, polygonOffsetFactor:1, polygonOffsetUnits:1,
  }))
  solid.add(new LineSegments(new EdgesGeometry(geometry,22),
    new LineBasicMaterial({color:'#2a4358',transparent:true,opacity:.7})))
  solid.position.set(item.x,item.y,item.z)
  solid.rotation.z = item.rotation
  return solid
}

function makeView(host) {
  const renderer = new WebGLRenderer({antialias:true,preserveDrawingBuffer:true})
  renderer.setPixelRatio(Math.min(devicePixelRatio,2))
  const scene = new Scene()
  scene.background = new Color('#f9fbfc')
  const light = new DirectionalLight('#ffffff',1.75)
  light.position.set(-7,-5,13)
  const mesh = new Group()
  scene.add(mesh, light, new HemisphereLight('#ffffff','#d6ddea',1.85))
  const note = document.createElement('div')
  note.className = 'note'
  host.append(renderer.domElement,note)
  return {host,renderer,mesh,scene,note}
}

export function comparison(container) {
  const views = ['before','after'].map(id=>makeView(document.getElementById(id)))
  // A single world-space camera controls both renderers. Align different IFC revisions
  // to the union of their bounds so moving an object does not recenter it separately.
  const camera = new OrthographicCamera(-1,1,1,-1,.01,1000)
  camera.up.set(0,0,1)
  const controls = new OrbitControls(camera,container)
  controls.maxPolarAngle = Math.PI*.81
  controls.minZoom = .15
  controls.maxZoom = 50
  let angle='iso', bounds=null
  const draw = ()=>views.forEach(v=>v.renderer.render(v.scene,camera))
  function reset() {
    if (!bounds) return
    const w=views[0].host.clientWidth, h=views[0].host.clientHeight
    if (!w || !h) return
    views.forEach(v=>v.renderer.setSize(w,h,false))
    const size = Math.max(.1,bounds.getSize(new Vector3()).length())
    const center=bounds.getCenter(new Vector3())
    const direction = {iso:[.65,-1,1.42], top:[0,-.000001,1], x:[-1,0,0], y:[0,-1,0]}[angle]
    camera.position.copy(center).addScaledVector(new Vector3(...direction).normalize(),size*3)
    camera.near=size*.01
    camera.far=size*10
    camera.lookAt(center)
    camera.zoom=1
    controls.target.copy(center)
    controls.update()
    camera.updateMatrixWorld()
    const ext=bounds.clone().applyMatrix4(camera.matrixWorldInverse).getSize(new Vector3())
    const half=Math.max(.05,ext.y,ext.x*h/w)*.54
    camera.top=half
    camera.bottom=-half
    camera.left=-half*w/h
    camera.right=half*w/h
    camera.updateProjectionMatrix()
    draw()
  }
  controls.addEventListener('change',draw)
  new ResizeObserver(reset).observe(container)
  return {
    show(left,right,selected,scope) {
      const frame=new Box3()
      views.forEach(({mesh, note},index)=>{
        for (const old of [...mesh.children]) {
          mesh.remove(old)
          old.traverse(obj=>{obj.material.dispose();obj.geometry.dispose()})
        }
        const input=index===0?left:right
        for (const item of input?.items || []) {
          if (!scope || item.id===scope) mesh.add(makeItem(item,selected))
        }
        note.textContent = mesh.children.length ? '' : !input ? '표시할 후보 장면이 없습니다.' : '이 장면에 해당 객체의 메시가 없습니다.'
        frame.expandByObject(mesh,true)
      })
      bounds=frame.isEmpty()?new Box3(new Vector3(-1,-1,-1),new Vector3(1,1,1)):frame
      reset()
    },
    setView(mode){angle=mode;reset()},
    reset,
  }
}
