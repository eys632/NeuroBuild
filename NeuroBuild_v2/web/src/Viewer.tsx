import { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

type Props = { project: string; revision: string; checksum: string; ready: boolean;
  selected: string | null; onSelect: (id: string, revision: string) => void; label: string };

export function Viewer({ project, revision, checksum, ready, selected, onSelect, label }: Props) {
  const mount = useRef<HTMLDivElement>(null);
  const objects = useRef<THREE.Mesh[]>([]);
  const callback = useRef(onSelect);
  callback.current = onSelect;
  const [status, setStatus] = useState('표시 파일 준비 중');
  const [count, setCount] = useState(0);

  useEffect(() => {
    const host = mount.current;
    if (!host || !ready) { setStatus('표시 파일 준비 중'); return; }
    let disposed = false;
    const abort = new AbortController();
    const scene = new THREE.Scene();
    scene.background = new THREE.Color('#edf1f3');
    const camera = new THREE.PerspectiveCamera(40, 1, 0.01, 100000);
    let renderer: THREE.WebGLRenderer;
    try { renderer = new THREE.WebGLRenderer({ antialias: true }); }
    catch { setStatus('WebGL을 사용할 수 없습니다. IFC 다운로드는 가능합니다.'); return; }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.domElement.setAttribute('aria-label', `${label} 3D Viewer`);
    host.appendChild(renderer.domElement);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    scene.add(new THREE.HemisphereLight(0xffffff, 0x526171, 2.5));
    const light = new THREE.DirectionalLight(0xffffff, 2);
    light.position.set(6, 12, 8); scene.add(light);
    const ray = new THREE.Raycaster();
    const pointer = new THREE.Vector2();
    const select = (event: MouseEvent) => {
      const box = renderer.domElement.getBoundingClientRect();
      pointer.set((event.clientX-box.left)/box.width*2-1, -(event.clientY-box.top)/box.height*2+1);
      ray.setFromCamera(pointer, camera);
      const hit = ray.intersectObjects(objects.current, false)[0];
      if (hit?.object.userData.selectable) callback.current(hit.object.userData.global_id, revision);
    };
    renderer.domElement.addEventListener('click', select);
    const resize = () => { const width = host.clientWidth, height = host.clientHeight;
      renderer.setSize(width, height); camera.aspect = width / height; camera.updateProjectionMatrix(); };
    const observer = new ResizeObserver(resize); observer.observe(host); resize();
    setStatus('IFC에서 생성한 GLB 읽는 중'); setCount(0);
    fetch(`/api/projects/${project}/revisions/${revision}/viewer.glb`, { signal: abort.signal })
      .then(response => { if (!response.ok) throw new Error('VIEWER_LOAD_FAILED'); return response.arrayBuffer(); })
      .then(buffer => new GLTFLoader().parseAsync(buffer, ''))
      .then(gltf => {
        if (disposed) return;
        const binding = gltf.parser.json.extras;
        if (binding?.revision_id !== revision || binding?.source_sha256 !== checksum) throw new Error('VIEWER_REVISION_MISMATCH');
        const meshes: THREE.Mesh[] = [];
        gltf.scene.traverse(node => {
          if (node instanceof THREE.Mesh) {
            if (node.userData.revision_id !== revision || !node.userData.global_id) throw new Error('OBJECT_MAPPING_INVALID');
            node.geometry.computeVertexNormals();
            node.material = new THREE.MeshStandardMaterial({ color: '#598caa', roughness: 0.8, side: THREE.DoubleSide });
            meshes.push(node);
          }
        });
        if (!meshes.length) throw new Error('EMPTY_VIEWER');
        objects.current = meshes; scene.add(gltf.scene);
        const box = new THREE.Box3().setFromObject(gltf.scene);
        const center = box.getCenter(new THREE.Vector3()), size = box.getSize(new THREE.Vector3());
        const extent = Math.max(size.x, size.y, size.z, 1);
        camera.position.copy(center).add(new THREE.Vector3(extent*1.3, extent*1.15, extent*1.5));
        camera.near = Math.max(extent/10000, 0.001); camera.far = extent*100; camera.updateProjectionMatrix();
        controls.target.copy(center); controls.update();
        const grid = new THREE.GridHelper(extent*3, 16, '#abbcc6', '#d9e0e4');
        grid.position.set(center.x, box.min.y-0.01, center.z); scene.add(grid);
        const axisStart = new THREE.Vector3(box.min.x, box.min.y, box.max.z);
        scene.add(new THREE.ArrowHelper(new THREE.Vector3(1,0,0), axisStart, extent*0.4, '#c36124'));
        scene.add(new THREE.ArrowHelper(new THREE.Vector3(0,0,-1), axisStart, extent*0.4, '#24785d'));
        setCount(meshes.length); setStatus('표시 완료');
      }).catch(error => { if (!disposed && error.name !== 'AbortError') setStatus(error.message || 'VIEWER_LOAD_FAILED'); });
    renderer.setAnimationLoop(() => { controls.update(); renderer.render(scene, camera); });
    return () => {
      disposed = true; abort.abort(); observer.disconnect(); renderer.setAnimationLoop(null);
      renderer.domElement.removeEventListener('click', select); controls.dispose();
      scene.traverse(node => { if (node instanceof THREE.Mesh || node instanceof THREE.LineSegments) {
        node.geometry.dispose(); const materials = Array.isArray(node.material) ? node.material : [node.material];
        materials.forEach(material => material.dispose());
      }});
      objects.current = []; renderer.dispose(); renderer.domElement.remove();
    };
  }, [project, revision, checksum, ready]);

  useEffect(() => { objects.current.forEach(mesh => {
    (mesh.material as THREE.MeshStandardMaterial).color.set(mesh.userData.global_id === selected ? '#eea244' : '#598caa');
  }); }, [selected, count]);

  return <div className="viewer-wrap" data-testid={`viewer-${label}`} data-revision={revision}
    data-rendered-objects={count} data-selected-global-id={selected || ''}>
    <div className="viewer-canvas" ref={mount}/><div className="viewer-status">{status} · {count} 객체</div>
    <div className="axis-note"><span>주황 +X</span><span>초록 +Y</span> · 프로젝트 좌표 / m</div>
  </div>;
}
