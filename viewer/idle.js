const delay = 650;

export function idleTracing(canvas, camera, renderGuide) {
  const layer = document.querySelector('#refined');
  const ctx = layer.getContext('2d');
  const button = document.querySelector('#trace');
  const viewer = document.querySelector('#viewer');
  const compact = matchMedia('(pointer:coarse)').matches;
  const limit = compact ? 48 : 96;
  let model, worker, timer, watchdog, held = false, revision = 0, running = false;
  let supported = Boolean(ctx && window.OffscreenCanvas && window.Worker && window.createImageBitmap);
  let enabled = supported;
  const text = (en,ko) => document.documentElement.lang === 'ko' ? ko : en;

  function status(label) {
    button.hidden = !model;
    button.disabled = !supported;
    button.setAttribute('aria-pressed', enabled);
    if (!supported) {
      button.title = text('Path tracing unavailable on this device','이 환경에서는 패스 트레이싱을 사용할 수 없습니다');
      return;
    }
    button.title = enabled ? text('Disable path tracing','패스 트레이싱 끄기') : text('Enable path tracing','패스 트레이싱 켜기');
    button.textContent = label;
  }
  function stop() {
    revision++;
    clearTimeout(timer);
    clearTimeout(watchdog);
    layer.style.opacity = 0;
    if (running) worker?.postMessage({stop:true});
    running = false;
  }
  function dispose() {
    stop();
    if (worker) {
      worker.onmessage = worker.onerror = null;
      worker.terminate();
    }
    worker = null;
  }
  function fallback(reason) {
    console.warn('Path tracing unavailable:',reason);
    supported = enabled = false;
    dispose();
    changed();
  }
  function changed() {
    stop();
    if (!model) return;
    if (!enabled) {
      status(supported ? text('Path tracing off','패스 트레이싱 꺼짐') : text('Realtime only','실시간 모드'));
      return;
    }
    if (held || document.hidden) {
      status(text('Realtime','실시간 모드'));
      return;
    }
    status(text('Path tracing · Ready','패스 트레이싱 · 대기'));
    if (!viewer.hidden) {
      const id = revision;
      timer = setTimeout(() => start(id).catch(error => {
        if (revision === id) fallback(error);
      }),delay);
    }
  }
  function receive({data}) {
    if (data.error) return fallback(data.error);
    const {id,bitmap,count} = data;
    if (id !== revision || viewer.hidden) return bitmap.close();
    clearTimeout(watchdog);
    running = count < limit;
    if (running) watchdog = setTimeout(() => fallback('Trace timeout'),60000);
    if (layer.width !== bitmap.width || layer.height !== bitmap.height) {
      layer.width = bitmap.width;
      layer.height = bitmap.height;
    }
    ctx.clearRect(0,0,layer.width,layer.height);
    ctx.drawImage(bitmap,0,0);
    bitmap.close();
    layer.style.opacity = Math.min(.86, Math.pow(count / limit, .52));
    status(text('Path tracing','패스 트레이싱') + ' · ' + count + ' / ' + limit + (running ? '' : ' ✓'));
  }
  async function start(id) {
    if (id !== revision || !canvas.clientWidth) return;
    status(text('Preparing light paths…','광선 계산 준비 중…'));
    const width = canvas.clientWidth, height = canvas.clientHeight;
    const scale = Math.min(devicePixelRatio, Math.sqrt((compact ? 280000 : 800000)/(width*height)));
    camera.updateMatrixWorld();
    const payload = {id,limit,width:Math.round(width*scale),height:Math.round(height*scale),
      world:camera.matrixWorld.toArray(), projection:camera.projectionMatrix.toArray()};
    // Fresh color edges guide the bilateral filter. Capture only after
    // interaction ends, never during orbiting or zooming.
    renderGuide();
    const guide = await createImageBitmap(canvas, {imageOrientation:'flipY'});
    if (revision !== id) return guide.close();
    payload.guide = guide;
    if (!worker) {
      const maps = await Promise.all(model.maps.map(tex => createImageBitmap(tex.image)));
      if (revision !== id) return [...maps,guide].forEach(map => map.close());
      worker = new Worker(new URL('./trace-worker.js',import.meta.url), {type:'module'});
      worker.onmessage = receive;
      worker.onerror = e => fallback(e.message);
      worker.postMessage({...payload, maps, bytes:model.bytes, desk:model.desk},[...maps,guide]);
    } else worker.postMessage(payload,[guide]);
    running = true;
    watchdog = setTimeout(() => fallback('Trace timeout'),60000);
  }
  button.onclick = () => {
    enabled = !enabled;
    if (!enabled) dispose();
    changed();
  };
  document.addEventListener('visibilitychange',changed);
  return {
    attach(next) { model = next; },
    suspend() { model = null; held = false; dispose(); button.hidden = true; },
    hold() { held = true; changed(); },
    release() { held = false; changed(); },
    changed
  };
}
