import {
  Box3, Vector3, Scene, PerspectiveCamera, WebGLRenderer,
  AgXToneMapping, DirectionalLight, Spherical
} from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { finish, studioProbe, surfaceMaps } from './studio.js';
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js';

// One WebGL context for both items. Draw only on input, model changes and resize.
export function createViewer(canvas) {
  const renderer = new WebGLRenderer({canvas, antialias:true, alpha:true});
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.toneMapping = AgXToneMapping;
  const scene = new Scene();
  const key = new DirectionalLight(0xfff6eb, 1);
  scene.add(key);
  const camera = new PerspectiveCamera(32, 1, 0.01, 60);
  const controls = new OrbitControls(camera, canvas);
  controls.enablePan = false;
  controls.rotateSpeed = 0.65;
  controls.zoomSpeed = 0.9;
  controls.minDistance = 1.14;
  controls.maxDistance = 11;
  const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder);
  const models = new Map();
  let model, frame;
  function draw() {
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
    camera.position.setFromSpherical(new Spherical(distance, desk ? 1.13 : 1.225, desk ? .46 : -.405));
    controls.update();
    draw();
  }
  function zoom(scale) {
    camera.position.multiplyScalar(scale);
    controls.update();
  }
  canvas.onkeydown = event => {
    const actions = {
      ArrowLeft: () => controls.rotateLeft(.16), ArrowRight: () => controls.rotateLeft(-.16),
      ArrowUp: () => controls.rotateUp(.16), ArrowDown: () => controls.rotateUp(-.16),
      '+': () => zoom(.8), '=': () => zoom(.8), '-': () => zoom(1.25), Home: reset
    };
    if (Object.hasOwn(actions, event.key)) {
      event.preventDefault();
      actions[event.key]();
      controls.update();
    }
  };
  async function prepare(name) {
    const desk = name === 'desk';
    const [{scene: object}, maps] = await Promise.all([
      loader.loadAsync(name + '.glb'), surfaceMaps(desk)
    ]);

    const box = new Box3().setFromObject(object, true);
    const scale = 2 / box.getSize(new Vector3()).x;
    object.scale.setScalar(scale);
    object.position.copy(box.getCenter(new Vector3())).multiplyScalar(-scale);
    const probe = studioProbe(renderer, desk);
    const floor = finish(object, desk, maps, (box.max.y - box.min.y) * scale, probe);
    return {object, floor, desk, probe};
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
  function display(next) {
    if (model) scene.remove(model.object, model.floor);
    model = next;
    scene.add(model.object, model.floor);
    scene.environment = model.probe;
    key.position.set(-.5,.75,.5);
    key.intensity = model.desk ? 1.4 : .48;
    renderer.toneMappingExposure = model.desk ? 1.8 : 1.64;
    resize();
    reset();
  }
  return { load, display, zoom, reset };
}
