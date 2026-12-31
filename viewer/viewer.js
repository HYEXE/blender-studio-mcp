import {
  Box3, Vector3, Scene, PerspectiveCamera, WebGLRenderer, PMREMGenerator,
  ACESFilmicToneMapping, DirectionalLight, Spherical
} from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js';

// One WebGL context for both items. Draw only on input, model changes and resize.
export function createViewer(canvas) {
  const renderer = new WebGLRenderer({canvas, antialias:true, alpha:true});
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.toneMapping = ACESFilmicToneMapping;
  const scene = new Scene();
  const room = new RoomEnvironment();
  const generator = new PMREMGenerator(renderer);
  scene.environment = generator.fromScene(room, 0.035).texture;
  room.dispose();
  generator.dispose();
  const key = new DirectionalLight(0xfff6eb, 1.75);
  key.position.set(3, 6, 4);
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
    const desk = model === models.get('desk');
    const distance = (desk ? 3.78 : 3.48) * Math.max(1, 1.24/camera.aspect);
    camera.position.setFromSpherical(new Spherical(distance, desk ? 1.13 : 1.24, desk ? .45 : -.39));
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
  async function load(name) {
    if (models.has(name)) return models.get(name);
    const {scene: object} = await loader.loadAsync(name + '.glb');
    // The compact GLBs have no UV tangent basis for anisotropic shading.
    object.traverse(part => {
      if (part.material?.anisotropy) part.material.anisotropy = 0;
    });
    const box = new Box3().setFromObject(object, true);
    const scale = 2 / box.getSize(new Vector3()).x;
    object.scale.setScalar(scale);
    object.position.copy(box.getCenter(new Vector3())).multiplyScalar(-scale);
    models.set(name, object);
    return object;
  }
  function display(object) {
    if (model) scene.remove(model);
    model = object;
    scene.add(model);
    const desk = model === models.get("desk");
    scene.environmentRotation.y = desk ? 0 : 1.05;
    scene.environmentIntensity = desk ? 1 : .62;
    renderer.toneMappingExposure = desk ? .73 : 1.05;
    resize();
    reset();
  }
  return { load, display, zoom, reset };
}
