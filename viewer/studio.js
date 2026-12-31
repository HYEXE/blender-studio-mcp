import {
  Box3, Color, Scene, Mesh, MeshBasicMaterial, PlaneGeometry, PMREMGenerator,
  TextureLoader, MirroredRepeatWrapping, Float32BufferAttribute, Vector3
} from 'three';

// Softbox centers, sizes and tints from the original Blender sets, converted
// to Y-up. Intensities are radiance for the reflection probe, not lamp watts.
export const cameraRig = [
  [-145,197,105,212,126,0xfff6eb,6],
  [114,124,-95,160,36,0xddeeff,10],
  [190,15,88,48,167,0xffe4c8,6],
  [-87,35,200,21,103,0xddefff,5],
  [0,262,-32,93,230,0xffffff,9],
  [104,170,41,128,160,0xf2f7ff,8],
  [135,-80,203,60,135,0xe6edfa,3.2],
  [100,-18,210,80,26,0xf4f8ff,1.1],
  [78,32,193,55,14,0x8cafff,5],
  [73,42,188,54,3,0xffffff,12],
  [154,-28,99,16,71,0x9cb9ef,2],
  [38,-69,222,38,20,0xffdbad,1.6],
  [206,100,274,130,23,0xf2f6ff,6],
  [165,5,239,75,5,0xf2f6ff,8]
];
export const deskRig = [
  [-250,391,309,360,360,0xfff6ef,6],
  [360,181,139,360,360,0xfff6ec,2.4],
  [100,391,-301,360,360,0xf0f6ff,5]
];

export function studioProbe(renderer, desk) {
  const rig = new Scene();
  rig.background = new Color(desk ? .37 : .065, desk ? .36 : .065, desk ? .34 : .068);
  const quad = new PlaneGeometry();
  for (const [x,y,z,w,h,tint,power] of desk ? deskRig : cameraRig) {
    const card = new Mesh(quad, new MeshBasicMaterial({color:new Color(tint).multiplyScalar(power)}));
    card.position.set(x,y,z).multiplyScalar(.02);
    card.scale.set(w*.02,h*.02,1);
    card.lookAt(0,0,0);
    rig.add(card);
  }
  const generator = new PMREMGenerator(renderer);
  const probe = generator.fromScene(rig, 0, .05, 30);
  generator.dispose();
  quad.dispose();
  rig.children.forEach(card => card.material.dispose());
  return probe.texture;
}

// Map the baked Blender node samples in the normalized, unrotated model frame.
// This keeps grain continuous across separate meshes without expanding the GLBs.
function project(mesh, kind) {
  const geometry = mesh.geometry;
  const p = new Vector3();
  const positions = geometry.attributes.position;
  const uv = new Float32Array(positions.count * 2);
  for (let i = 0; i < positions.count; i++) {
    p.fromBufferAttribute(positions, i).applyMatrix4(mesh.matrixWorld);
    let u, v;
    if (kind === 'oak') {
      u = p.x * .5;
      v = p.y - p.z;
    } else if (kind === 'leg') {
      u = p.y;
      v = (p.x + p.z) * 2;
    } else if (kind === 'leather') {
      u = (p.x + p.z * .65) * 1.72;
      v = p.y * 1.72;
    } else {
      u = (p.x + p.z) * 1.25;
      v = (p.y - p.z) * 1.25;
    }
    uv[i*2] = .5 + u;
    uv[i*2+1] = .5 + v;
  }
  geometry.setAttribute('uv', new Float32BufferAttribute(uv, 2));
}

export async function surfaceMaps(desk) {
  const loader = new TextureLoader();
  const names = desk ? ['desk-contact','oak','top-contact'] : ['avera-contact','leather','satin'];
  return Promise.all(names.map(name => loader.loadAsync(name + '.webp')));
}

export function normalizeModel(object) {
  const box = new Box3().setFromObject(object, true);
  const scale = 2 / box.getSize(new Vector3()).x;
  object.scale.setScalar(scale);
  object.position.copy(box.getCenter(new Vector3())).multiplyScalar(-scale);
  return (box.max.y - box.min.y) * scale;
}

export function finish(object, desk, maps, height, probe) {
  const [contact, grain, detail] = maps;
  for (const texture of desk ? [grain] : [grain,detail]) {
    texture.wrapS = texture.wrapT = MirroredRepeatWrapping;
    texture.anisotropy = 4;
  }
  applyMaterials(object, grain, detail, probe, false);
  // A top-facing transparent receiver disappears when looking up from below.
  function receiver(map, y, opacity, width=4, depth=4) {
    const plane = new Mesh(new PlaneGeometry(width,depth), new MeshBasicMaterial({
      color:0x000000, transparent:true, alphaMap:map, opacity, depthWrite:false
    }));
    plane.rotation.x = -Math.PI / 2;
    plane.position.y = y;
    plane.renderOrder = -1;
    return plane;
  }
  const floor = receiver(contact, -height/2, desk ? .22 : .98);
  if (desk) {
    const top = receiver(detail, 0, .22, 2, .918);
    detail.repeat.set(.5,.918/4);
    detail.offset.set(.25,.5-.918/8+.0055/3.44);
    floor.add(top);
    top.rotation.x = 0;
    top.position.set(0, .0055*2/1.72, .809*2/1.72+.001);
  }
  return floor;
}

export function applyMaterials(object, grain, detail, probe, tracing) {
  object.updateMatrixWorld(true);
  object.traverse(mesh => {
    if (!mesh.isMesh) return;
    const m = mesh.material;
    if (m.anisotropy) m.anisotropy = 0;
    if (m.name === 'Honey oak' || m.name.startsWith('Walnut')) {
      project(mesh, m.name.includes('end grain') ? 'leg' : 'oak');
      if (m.name === 'Honey oak') m.color.setRGB(1.55,1.05,.98);
      else m.color.setRGB(.56,.31,.27);
      m.map = grain;
      if (!tracing) m.bumpMap = grain;
      m.bumpScale = .045;
    } else if (m.name.startsWith('15 /')) {
      project(mesh, 'leather');
      if (tracing) m.normalMap = grain;
      else m.bumpMap = grain;
      m.bumpScale = 1.05;
      m.color.setRGB(.016,.014,.013);
      m.roughness = .55;
    } else if (/^0[1-4] /.test(m.name)) {
      project(mesh, 'metal');
      if (tracing) m.normalMap = detail;
      else m.bumpMap = detail;
      m.bumpScale = .07;
    } else if (m.name === 'Juniper') {
      m.color.setRGB(.002,.074,.063);
      m.roughness = .38;
    } else if (m.name === 'Brushed brass') {
      m.color.setRGB(.75,.385,.095);
      m.roughness = .29;
    } else if (m.name === 'Linen.002') {
      m.color.setRGB(1,.39,.095);
    } else if (m.name.startsWith('22 /')) {
      m.color.setRGB(.0015,.003,.007);
      m.roughness = .36;
      m.metalness = .94;
      m.envMap = probe;
      m.envMapIntensity = .11;
    } else if (/^0[56] /.test(m.name)) {
      m.color.setRGB(.011,.012,.013);
      m.envMap = probe;
      m.envMapIntensity = .4;
    } else if (/^(18|19|20|21) /.test(m.name)) {
      m.opacity = m.name.startsWith('21') ? .16 : .055;
      m.depthWrite = false;
      m.forceSinglePass = true;
      m.envMap = probe;
      m.envMapIntensity = .24;
      if (m.name.startsWith('18')) {
        // Keep the coating transparent except where it reflects the strip lights.
        m.onBeforeCompile = shader => {
          shader.fragmentShader = shader.fragmentShader.replace('#include <opaque_fragment>', `
            vec3 ray = inverseTransformDirection(reflect(-geometryViewDir, normal), viewMatrix);
            vec2 uv = ray.xy / max(.01, ray.z);
            vec2 d = abs(uv - vec2(.46, .09)) - vec2(.127, .038);
            vec2 e = abs(uv - vec2(.46, .155)) - vec2(.096, .006);
            float strip = 1.0 - smoothstep(-.004,.004,min(max(d.x,d.y),max(e.x,e.y)));
            outgoingLight = mix(outgoingLight * vec3(.04,.07,.17),vec3(.045,.078,.52),strip);
            vec2 amber = abs(uv - vec2(.225, .10)) - vec2(.052, .028);
            float rim = 1.0 - smoothstep(-.005,.005,max(amber.x,amber.y));
            outgoingLight = mix(outgoingLight,vec3(.56,.31,.15),rim);
            diffuseColor.a = mix(.56,.94,max(strip,rim));
            #include <opaque_fragment>
          `);
        };
      }
    }
  });
}
