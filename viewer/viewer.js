import { idleTracing } from './idle.js';
import {
  Scene, PerspectiveCamera, WebGLRenderer,
  AgXToneMapping, DirectionalLight, Spherical
} from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { finish, normalizeModel, studioProbe, surfaceMaps } from './studio.js';
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js';

// One WebGL context for both items. Draw only on input, model changes and resize.
export function createViewer(canvas, onInteract) {
  const renderer = new WebGLRenderer({canvas, antialias:true, alpha:true});
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.toneMapping = AgXToneMapping;
  const scene = new Scene();
  const key = new DirectionalLight(0xfff6eb, 1);
  scene.add(key);
  const camera = new PerspectiveCamera(32, 1, 0.01, 60);
  // An ordinary wheel must remain native page scroll, even over WebGL.
  canvas.addEventListener('wheel', event => {
    if (!event.ctrlKey && !event.metaKey && !document.fullscreenElement) event.stopImmediatePropagation();
  }, {capture:true, passive:true});
  const controls = new OrbitControls(camera, canvas);
  canvas.style.touchAction = 'pan-y';
  controls.enablePan = false;
  controls.rotateSpeed = 0.65;
  controls.zoomSpeed = 0.9;
  controls.minDistance = 1.14;
  controls.maxDistance = 11;
  const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder);
  const models = new Map();
  let model, frame;
  const tracing = idleTracing(canvas, camera, () => renderer.render(scene, camera));
  controls.addEventListener('start', () => { onInteract(); tracing.hold(); });
  controls.addEventListener('end', tracing.release);
  function draw() {
    tracing.changed();
    if (frame) return;
    frame = requestAnimationFrame(() => {
      frame = null;
      if (model && canvas.clientWidth) renderer.render(scene, camera);
    });
  }
  controls.addEventListener('change', draw);
  function resize() {
    const {clientWidth:w, clientHeight:h} = canvas;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    camera.aspect = w/h;
    camera.setViewOffset(w, h, 0, Math.min(h * .05, 24), w, h);
    camera.updateProjectionMatrix();
    draw();
  }
  new ResizeObserver(resize).observe(canvas);
  function reset() {
    const desk = model.desk;
    const distance = (desk ? 6.65 : 4.94) * Math.max(1, 1.24/camera.aspect);
    camera.fov = desk ? 18.5 : 22;
    camera.updateProjectionMatrix();
    controls.target.set(0,0,0);
    camera.position.setFromSpherical(new Spherical(distance, desk ? 1.13 : 1.225, desk ? .46 : -.405));
    controls.update();
    draw();
  }
  // Angles are unwrapped to take a continuous route around the rear.
  // Each stop holds briefly so trackpad users can inspect the details.
  const stops = [
    [4.94,1.225,-.405,0,0,0],
    [2.38,1.46,.13,.018,-.108,.38],
    [2.85,.36,.52,-.22,.4,-.25],
    [4.9,1.34,2.81,0,0,0],
    [4.94,1.225,Math.PI*2-.405,0,0,0]
  ];
  function pose(progress) {
    const part = Math.min(3,Math.floor(progress*4));
    const phase = Math.max(0,Math.min(1,(progress*4-part-.085)/.83));
    const t = phase*phase*(3-2*phase);
    const [radius,polar,angle,x,y,z] = model.desk
      ? [6.65,1.13,-.72+1.18*progress,0,0,0]
      : stops[part].map((v,i) => v+(stops[part+1][i]-v)*t);
    controls.target.set(x,y,z);
    camera.position.setFromSpherical(new Spherical(radius*Math.max(1,1.24/camera.aspect),polar,angle)).add(controls.target);
    controls.update();
  }
  function zoom(scale) {
    camera.position.sub(controls.target).multiplyScalar(scale).add(controls.target);
    controls.update();
  }
  canvas.onkeydown = event => {
    const actions = {
      ArrowLeft: () => controls.rotateLeft(.16), ArrowRight: () => controls.rotateLeft(-.16),
      ArrowUp: () => controls.rotateUp(.16), ArrowDown: () => controls.rotateUp(-.16),
      '+': () => zoom(.8), '=': () => zoom(.8), '-': () => zoom(1.25), Home: reset
    };
    if (Object.hasOwn(actions, event.key)) {
      onInteract();
      event.preventDefault();
      actions[event.key]();
      controls.update();
    }
  };
  async function prepare(name) {
    const desk = name === 'desk';
    const [bytes, maps] = await Promise.all([
      fetch(name + '.glb').then(response => {
        if (!response.ok) throw Error('Model unavailable');
        return response.arrayBuffer();
      }), surfaceMaps(desk)
    ]);
    const {scene:object} = await loader.parseAsync(bytes, '');

    const height = normalizeModel(object);
    const probe = studioProbe(renderer, desk);
    const floor = finish(object, desk, maps, height, probe);
    return {object, floor, desk, probe, bytes, maps: maps.slice(1,desk?2:3)};
  }
  function load(name) {
    if (!models.has(name)) {
      models.set(name, prepare(name).catch(error => {
        models.delete(name);
        throw error;
      }));
    }
    return models.get(name);
  }
  function snapshot() {
    return { position: camera.position.clone(), target: controls.target.clone() };
  }
  function display(next, saved) {
    if (model) scene.remove(model.object, model.floor);
    model = next;
    tracing.attach(model);
    scene.add(model.object, model.floor);
    scene.environment = model.probe;
    key.position.set(-.5,.75,.5);
    key.intensity = model.desk ? 1.4 : .48;
    renderer.toneMappingExposure = model.desk ? 1.8 : 1.64;
    resize();
    reset();
    if (saved) {
      camera.position.copy(saved.position);
      controls.target.copy(saved.target);
      controls.update();
    }
  }
  return { load, display, snapshot, zoom, reset, pose, translate:tracing.changed, suspend:tracing.suspend };
}
