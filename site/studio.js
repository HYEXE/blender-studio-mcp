const $ = selector => document.querySelector(selector);
const params = new URLSearchParams(location.search);
let ko = (params.get('lang') || navigator.language).startsWith('ko');
const choose = (en,kr) => ko ? kr : en;
const translations = new Map(Array.from(document.querySelectorAll('[data-ko]'), el => [el,el.textContent]));
const buttons = Array.from($('#clients').children);
let client = 'codex';
const slides = [
  ['hero','AVERA R3','AVERA R3'], ['lens','Optics','광학 렌즈'],
  ['dial','Shutter dial','셔터 다이얼'], ['back','Film door','필름 도어']
];
let slide = 0;
function photograph(n) {
  slide = (n + slides.length) % slides.length;
  const [file,en,kr] = slides[slide];
  $('#heroArt').src = file + '.webp';
  $('#heroArt').alt = choose(en,kr);
  $('#counter').textContent = '0' + (slide+1) + ' / 04　 —　 ' + choose(en,kr);
}
$('#prev').onclick = () => photograph(slide-1);
$('#next').onclick = () => photograph(slide+1);
function selectClient(name) {
  client = name;
  buttons.forEach(button => button.setAttribute('aria-pressed', button.dataset.client === name));
  const suffix = document.createElement("span");
  suffix.textContent = "--client " + name;
  $("#cmd").replaceChildren("uvx blender-studio-mcp-server@1.0.1 setup ", suffix);
  $('#tip').textContent = name === 'json'
    ? choose('Paste the printed JSON into your MCP client settings.', '출력된 JSON을 MCP 클라이언트 설정에 붙여 넣으세요.')
    : choose('Run in a terminal with uv and the client CLI installed.', 'uv와 클라이언트 CLI 설치 후 터미널에서 실행하세요.');
  $('output').textContent = '';
}
buttons.forEach(button => button.onclick = () => selectClient(button.dataset.client));
let timer;
$('#copy').onclick = async () => {
  try {
    await navigator.clipboard.writeText($('#cmd').textContent);
    $('output').textContent = choose('Copied','복사됨');
  } catch {
    window.getSelection().selectAllChildren($('#cmd'));
    $('output').textContent = choose('Select and copy manually','선택한 명령을 직접 복사하세요');
  }
  clearTimeout(timer);
  timer = setTimeout(() => $('output').textContent = '', 2200);
};

const chapters = [
  ['AVERA R3','AVERA R3', $('#story').textContent, $('#story').dataset.ko],
  ['Coated optics','렌즈 코팅','Watch the blue reflections travel across layers of optical glass as the viewing angle changes.','시점에 따라 렌즈 표면의 파란 반사광이 움직입니다. 금속 링 안쪽의 조리개도 살펴보세요.'],
  ['Shutter dial','셔터 다이얼','Look down at the engraved speed dial, winding lever and accessory shoe on the satin chrome plate.','위에서 내려다보면 새틴 크롬 상판 위에 셔터 속도 눈금, 필름 감기 레버와 액세서리 슈가 보입니다.'],
  ['Film door','필름 도어','Turn the camera around to see the rear finder and the pebbled leather wrapping the film door.','카메라 뒷면의 뷰파인더와 필름 도어를 감싼 가죽의 오돌토돌한 질감을 확인하세요.'],
  ['Your angle','원하는 각도로','Drag to find a view. Stop moving to let the path tracer refine the light and reflections.','직접 돌려 원하는 구도를 찾아보세요. 손을 놓으면 패스 트레이싱이 빛과 반사 표현을 다듬습니다.']
];
let chapter = 0;
function describe(i) {
  chapter = i;
  const [en,kr,copy,translated] = chapters[i];
  $('#chapter').textContent = choose(en,kr);
  $('#story').textContent = choose(copy,translated);
}
const viewer = $('#viewer');
const canvas = $('#orbit');
function language(korean) {
  ko = korean;
  document.documentElement.lang = ko ? 'ko' : 'en';
  for (const [el,en] of translations) el.textContent = el.dataset.failed
    ? choose('Showing the Cycles render. 3D is unavailable.','3D를 불러오지 못해 Cycles 렌더를 표시합니다.')
    : choose(en,el.dataset.ko);
  for (const el of document.querySelectorAll('.instructions')) el.hidden = el.lang !== document.documentElement.lang;
  for (const el of document.querySelectorAll('#language button')) el.setAttribute('aria-pressed', el.lang === document.documentElement.lang);
  $('#guide').href = $('#docs').href = 'https://github.com/HYEXE/blender-studio-mcp/blob/main/README.' + choose('en','ko') + '.md';
  for (const [id,en,kr] of [['copy','Copy command','명령 복사'],['prev','Previous render','이전 렌더'],['next','Next render','다음 렌더'],['minus','Zoom out','축소'],['plus','Zoom in','확대'],['full','Toggle fullscreen','전체 화면 전환']]) {
    $('#'+id).ariaLabel = choose(en,kr);
  }
  selectClient(client);
  photograph(slide);
  describe(chapter);
}
for (const button of document.querySelectorAll('#language button')) {
  button.onclick = () => {
    language(button.lang === 'ko');
    params.set('lang',button.lang);
    history.replaceState(null,'','?'+params+location.hash);
    engine?.translate();
  };
}
language(ko);

const reduced = matchMedia('(prefers-reduced-motion: reduce)');
const tour = $('#showcase');
const pin = $('.pin');
const slots = [$('#avera'),$('#desk')];
const comparisons = Array.from(document.querySelectorAll('.compare'));
const clamp = value => Math.min(1,Math.max(0,value));
for (const section of comparisons) {
  const input = section.querySelector('input');
  input.oninput = () => {
    section.dataset.manual = 'true';
    section.style.setProperty('--x',input.value+'%');
  };
}
const saved = new Map();
let engine, modulePromise, active, pending = 0, manual = false, lastProgress;
function getEngine() {
  modulePromise ??= import('./viewer.bundle.js').then(({createViewer}) => {
    engine = createViewer(canvas, () => { manual = true; });
    return engine;
  });
  return modulePromise;
}
function fallback(slot) {
  if (!slot || active !== slot) return;
  engine?.suspend();
  slot.classList.remove('live');
  viewer.hidden = true;
  const hint = slot.parentElement.querySelector('.hint');
  hint.dataset.failed = 'true';
  hint.textContent = choose('Showing the Cycles render. 3D is unavailable.','3D를 불러오지 못해 Cycles 렌더를 표시합니다.');
}
async function activate(slot) {
  const token = ++pending;
  if (manual && active && !viewer.hidden) saved.set(active,engine.snapshot());
  engine?.suspend();
  active?.classList.remove('live');
  active = slot;
  viewer.hidden = true;
  if (!slot) return;
  try {
    const app = await getEngine();
    if (token !== pending) return;
    const model = await app.load(slot.id);
    if (token !== pending) return;
    slot.append(viewer);
    viewer.dataset.current = slot.id;
    canvas.ariaLabel = slot.id === 'avera' ? 'AVERA R3' : choose('Oak desk','오크 책상');
    const hint = slot.parentElement.querySelector('.hint');
    delete hint.dataset.failed;
    hint.textContent = choose(translations.get(hint),hint.dataset.ko);
    manual = saved.has(slot);
    lastProgress = undefined;
    viewer.hidden = false;
    slot.classList.add('live');
    app.display(model,saved.get(slot));
    update();
  } catch (error) {
    if (token === pending) fallback(slot);
    console.warn(error);
  }
}
canvas.addEventListener('webglcontextlost', () => fallback(active));
canvas.addEventListener('webglcontextrestored', () => { if (active) activate(active); });
$('#plus').onclick = () => { manual=true; engine.zoom(.8); };
$('#minus').onclick = () => { manual=true; engine.zoom(1.25); };
$('#home3d').onclick = canvas.ondblclick = () => { manual=true; engine.reset(); };
if (!viewer.requestFullscreen || !document.fullscreenEnabled) $('#full').hidden = true;
$('#full').onclick = () => document.fullscreenElement ? document.exitFullscreen() : viewer.requestFullscreen();

// Only the nearest visible exhibit owns the live canvas and tracing worker.
function update() {
  if (document.fullscreenElement) return;
  const h = innerHeight, nav = $('header').offsetHeight;
  const tourBounds = tour.getBoundingClientRect();
  const progress = reduced.matches ? 0 : clamp((nav-tourBounds.top)/Math.max(1,tourBounds.height-pin.offsetHeight));
  const step = Math.round(progress*4);
  if (chapter !== step) describe(step);
  $('#progress').style.width = (10+90*progress)+'%';
  let visible = null, best = .16;
  for (const slot of slots) {
    const r = slot.getBoundingClientRect();
    const fraction = (Math.min(r.bottom,h)-Math.max(nav,r.top))/Math.min(h-nav,r.height);
    if (fraction > best) { best = fraction; visible = slot; }
  }
  if (visible !== active) activate(visible);
  if (active && !viewer.hidden && !reduced.matches) {
    const r = active.getBoundingClientRect();
    const phase = active.id==='avera' ? progress : clamp((h-r.top)/(h*.52+r.height*.5));
    if (lastProgress !== phase) {
      if (lastProgress !== undefined && active.id === 'avera') {
        manual = false;
        saved.delete(active);
      }
      lastProgress=phase;
      if (!manual) engine.pose(phase);
    }
  }
  for (const section of comparisons) {
    if (section.dataset.manual || reduced.matches) continue;
    const r = section.getBoundingClientRect();
    if (r.top>h || r.bottom<0) continue;
    const center = (r.top + r.height / 2) / h;
    const progress = section.classList.contains('fix')
      ? clamp((.82-center)/.42)
      : clamp((.92-center)/.83);
    const x = Math.round(92-84*progress);
    section.querySelector('input').value=x;
    section.style.setProperty('--x',x+'%');
  }
}
let queued=false;
function schedule() {
  if (queued) return;
  queued=true;
  requestAnimationFrame(()=>{queued=false; update();});
}
window.addEventListener('scroll',schedule,{passive:true});
window.addEventListener('resize',schedule);
document.addEventListener('fullscreenchange',schedule);
reduced.addEventListener('change',schedule);
const warm = new IntersectionObserver(entries => {
  for (const entry of entries) if (entry.isIntersecting) {
    warm.unobserve(entry.target);
    getEngine().then(app=>app.load(entry.target.id)).catch(()=>{});
  }
},{rootMargin:'160px'});
for (const slot of slots) warm.observe(slot);
const direct = {avera:tour,desk:$('#furniture')};
if (!location.hash && Object.hasOwn(direct,params.get('model'))) {
  direct[params.get('model')].scrollIntoView({block:params.get('model')==='desk'?'center':'start'});
}
update();
