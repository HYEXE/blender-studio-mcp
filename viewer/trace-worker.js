import { expandGeometry } from './trace-geometry.mjs';
// This worker owns all BVH construction, GPU accumulation and filtering.
// A completed sample is transferred to the UI only for the current view.
import {
  Scene, PerspectiveCamera, WebGLRenderer, Vector3, Color, Texture,
  MirroredRepeatWrapping, Mesh, PlaneGeometry, MeshStandardMaterial,
  AgXToneMapping, ShaderMaterial, NoBlending, FrontSide
} from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js';
import { FullScreenQuad } from 'three/addons/postprocessing/Pass.js';
import { WebGLPathTracer, ProceduralEquirectTexture } from 'three-gpu-pathtracer';
import { MeshBVH, CENTER } from 'three-mesh-bvh';
import { cameraRig, deskRig, normalizeModel, applyMaterials } from './studio.js';

const camera = new PerspectiveCamera();
const target = new OffscreenCanvas(1, 1);
let renderer, tracer, gl, pending, job, timer, fence;

// Integrate the same studio cards as the realtime PMREM, without prefiltering.
// Importance sampling chooses directions from this HDR panorama.
function environment(desk) {
  const panels = (desk ? deskRig : cameraRig).map(([x,y,z,w,h,tint,power]) => {
    const n = new Vector3(x,y,z);
    const length = n.length();
    n.normalize();
    const right = new Vector3(n.z,0,-n.x).normalize().multiplyScalar(length*2/w);
    const up = new Vector3().crossVectors(n,right).normalize().multiplyScalar(length*2/h);
    return {n,right,up,light:new Color(tint).multiplyScalar(power)};
  });
  const map = new ProceduralEquirectTexture(768,384);
  const dir = new Vector3();
  map.generationCallback = ({phi,theta}, uv, coord, color) => {
    dir.setFromSphericalCoords(1,phi,Math.PI/2-theta);
    color.setScalar(desk ? .37 : .065);
    for (const {n,right,up,light} of panels) {
      const d = dir.dot(n);
      if (Math.abs(dir.dot(right)) < d && Math.abs(dir.dot(up)) < d) color.copy(light);
    }
  };
  map.update();
  return map;
}

// The tracer consumes tangent-space normals rather than raster derivatives.
function texture(bitmap, strength) {
  const {width:w,height:h} = bitmap;
  const canvas = new OffscreenCanvas(w,h);
  const ctx = canvas.getContext('2d');
  ctx.drawImage(bitmap,0,0);
  bitmap.close();
  if (strength) {
    const pixels = ctx.getImageData(0,0,w,h);
    const src = pixels.data.slice();
    const v = new Vector3();
    for (let y=0; y<h; y++) for (let x=0; x<w; x++) {
      const i = (y*w+x)*4;
      v.set((src[x?i-4:i]-src[x<w-1?i+4:i])*strength,
        (src[y<h-1?i+w*4:i]-src[y?i-w*4:i])*strength,255).normalize();
      pixels.data[i] = (v.x+1)*127.5;
      pixels.data[i+1] = (v.y+1)*127.5;
      pixels.data[i+2] = (v.z+1)*127.5;
    }
    ctx.putImageData(pixels,0,0);
  }
  const tex = new Texture(canvas);
  tex.wrapS = tex.wrapT = MirroredRepeatWrapping;
  tex.needsUpdate = true;
  return tex;
}

async function setup({bytes,desk,maps}) {
  gl = target.getContext('webgl2',{alpha:true,antialias:false});
  if (!gl || !gl.getExtension('EXT_color_buffer_float')) throw Error('Floating-point WebGL2 unavailable');
  renderer = new WebGLRenderer({canvas:target,context:gl,alpha:true});
  renderer.debug.onShaderError = (context, program) => { throw Error(context.getProgramInfoLog(program) || 'Shader compilation failed'); };
  renderer.toneMapping = AgXToneMapping;
  renderer.toneMappingExposure = desk ? 2.4 : 1.95;
  const scene = new Scene();
  const {scene:object} = await new GLTFLoader().setMeshoptDecoder(MeshoptDecoder).parseAsync(bytes,'');
  expandGeometry(object);
  const height = normalizeModel(object);
  const grain = texture(maps[0],desk ? 0 : .8);
  const satin = desk ? null : texture(maps[1],.26);
  applyMaterials(object, grain, satin, null, true);
  object.traverse(mesh => {
    if (!mesh.isMesh) return;
    const m = mesh.material;
    if (m.transparent) {
      m.opacity = 1;
      m.transparent = false;
      m.side = FrontSide;
      m.transmission = 1;
      m.specularColor = new Color(.22,.35,.95);
      m.specularIntensity = .6;
      m.metalness = 0;
      m.ior = 1.46;
      m.color.setRGB(.66,.76,.92);
      m.roughness = .012;
    }
  });
  // Primary rays leave the background and Cycles contact shadow visible.
  // Secondary rays see the real ground for reflections and indirect light.
  const ground = new Mesh(new PlaneGeometry(12,12),new MeshStandardMaterial({color:desk?0xeee6dd:0x303134}));
  ground.material.matte = true;
  ground.rotation.x = -Math.PI/2;
  ground.position.y = -height/2-.0001;
  scene.add(object,ground);
  scene.environment = environment(desk);
  tracer = new WebGLPathTracer(renderer);
  tracer.renderToCanvas = false;
  tracer.rasterizeScene = false;
  tracer.renderDelay = 0;
  tracer.bounces = 4;
  tracer.transmissiveBounces = 6;
  tracer.filterGlossyFactor = .32;
  tracer.setBVHWorker({
    async generate(geometry) {
      return new MeshBVH(geometry,{strategy:CENTER, maxLeafSize:6, indirect:true});
    }
  });
  await tracer.setSceneAsync(scene,camera);
}

// Edge-aware reconstruction runs only on the displayed image. The linear
// accumulation buffer remains untouched for the following samples.
const output = new FullScreenQuad(new ShaderMaterial({
  blending:NoBlending,depthTest:false,depthWrite:false,
  uniforms:{image:{value:null}, guide:{value:null}, sigma:{value:0}},
  vertexShader:'varying vec2 vUv; void main(){vUv=uv; gl_Position=vec4(position.xy,0.,1.);}',
  fragmentShader:`
    varying vec2 vUv;
    uniform sampler2D image;
    uniform sampler2D guide;
    uniform float sigma;
    vec4 sampleAt(ivec2 p){
      vec4 v=texelFetch(image,clamp(p,ivec2(0),textureSize(image,0)-1),0);
      return vec4(toneMapping(max(vec3(0.),v.rgb)),v.a);
    }
    void main(){
      ivec2 p=ivec2(vUv*vec2(textureSize(image,0)));
      vec4 c=sampleAt(p);
      vec4 ref=texture2D(guide,vUv);
      vec2 delta=1.0/vec2(textureSize(image,0));
      vec3 total=vec3(0.);
      float weight=0.;
      for(int y=-2;y<=2;y++) for(int x=-2;x<=2;x++){
        vec4 n=sampleAt(p+ivec2(x,y));
        vec4 edge=texture2D(guide,vUv+delta*vec2(x,y))-ref;
        vec4 d=n-c;
        float w=exp(-dot(edge,edge)*45.0-dot(d,d)*sigma-float(x*x+y*y)*.23);
        weight+=w;
        total+=n.rgb*w;
      }
      gl_FragColor=vec4(total/weight,c.a);
      #include <colorspace_fragment>
      gl_FragColor.rgb*=gl_FragColor.a;
    }`
}));

function fail(error) {
  clearTimeout(timer);
  self.postMessage({error:String(error)});
}
function step() {
  try {
    if (gl.isContextLost()) throw Error('Lost tracing context');
    // Keep at most one tile queued so input can reclaim the GPU.
    if (fence) {
      const status = gl.clientWaitSync(fence,0,0);
      if (status===gl.TIMEOUT_EXPIRED) {
        timer=setTimeout(step,4);
        return;
      }
      if (status===gl.WAIT_FAILED) throw Error('GPU sync failed');
      gl.deleteSync(fence);
      fence=null;
    }
    if (tracer.isCompiling) {
      timer=setTimeout(step,16);
      return;
    }
    tracer.renderSample();
    const count = tracer.samples;
    if (count && Number.isInteger(count) && (count<=4 || count%4===0)) {
      output.material.uniforms.image.value = tracer.target.texture;
      output.material.uniforms.sigma.value = Math.min(8,2+count*.06);
      output.render(renderer);
      const bitmap = target.transferToImageBitmap();
      self.postMessage({id:job.id,count,bitmap},[bitmap]);
    }
    if (count>=job.limit) return;
    fence = gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE,0);
    gl.flush();
    timer=setTimeout(step,0);
  } catch(error) { fail(error); }
}

self.onmessage = async ({data}) => {
  clearTimeout(timer);
  job=data;
  if (data.stop) return;
  try {
    pending ??= setup(data);
    await pending;
    if (job!==data) return data.guide.close();
    const prev = output.material.uniforms.guide.value;
    if (prev) {
      prev.image.close();
      prev.dispose();
    }
    const guide = new Texture(data.guide);
    guide.needsUpdate = true;
    output.material.uniforms.guide.value = guide;
    const {width,height,world,projection} = data;
    if (width !== target.width || height !== target.height) renderer.setSize(width,height,false);
    tracer.tiles.set(Math.ceil(width/340),Math.ceil(height/340));
    camera.matrixAutoUpdate=false;
    camera.matrix.fromArray(world);
    camera.matrixWorldNeedsUpdate=true;
    camera.projectionMatrix.fromArray(projection);
    camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert();
    tracer.updateCamera();
    step();
  } catch(error) { fail(error); }
};
