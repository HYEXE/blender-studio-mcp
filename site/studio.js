const $ = selector => document.querySelector(selector);
const repo = 'https://github.com/HYEXE/blender-studio-mcp/blob/v1.0.1/';
const works = [
  ['avera', 'AVERA R3', 'AVERA R3', '559 meshes · Cycles · RC2', '메시 559개 · Cycles · RC2', 'README.md'],
  ['desk', 'Oak desk', '오크 책상', '32 parts · Cycles', '부품 32개 · Cycles', 'examples/desk.py'],
  ['desk-sheet', 'Six views', '6방향 뷰', 'Desk · Contact sheet', '책상 · 시점별 비교', 'docs/phase-3.md'],
  ['comparison', 'Placement repair', '배치 보정', 'Before and after · SDK', '보정 전후 비교 · SDK', 'examples/placement.py']
];
const modal = $('dialog');
let index = 0;
let ko = (new URLSearchParams(location.search).get('lang') || navigator.language).startsWith('ko');
let client = 'codex';
const choose = (en, kr) => ko ? kr : en;
const buttons = Array.from($('#clients').children);
const thumbs = works.map(([file], i) => {
  const button = document.createElement('button');
  const img = new Image();
  img.alt = '';
  img.src = file + '.png';
  button.append(img);
  button.onclick = () => show(i);
  $('#thumbs').append(button);
  return button;
});

function show(i) {
  index = (i + works.length) % works.length;
  const work = works[index];
  $("#open3d").style.display = index === 3 ? "none" : "";
  const title = work[ko ? 2 : 1];
  const description = work[ko ? 4 : 3];
  $('#art').src = work[0] + '.png';
  $('#art').style.objectFit = index ? 'contain' : 'cover';
  $('#expand').style.background = index === 1 ? '#e1dcd8' : '#19252a';
  $('#art').alt = title;
  $('#title').textContent = title;
  $('#description').textContent = description;
  $('#expand').ariaLabel = choose('Enlarge ', '확대 · ') + title;
  thumbs.forEach((button, n) => {
    button.ariaLabel = works[n][ko ? 2 : 1];
    button.setAttribute('aria-pressed', n === index);
  });
  if (modal.open) {
    $('#large').src = $('#art').src;
    $('#large').alt = title;
    $('dialog b').textContent = title;
    $('#source').href = repo + work[5];
    $('#source').textContent = work[5].endsWith('.py') ? choose('Example code ↗','예제 코드 ↗') : choose('Details ↗','상세 설명 ↗');
  }
}
$('#prev').onclick = () => show(index - 1);
$('#next').onclick = () => show(index + 1);
$('#expand').onclick = () => { modal.showModal(); show(index); };
$('#close').onclick = () => modal.close();
modal.onclick = event => { if (event.target === modal) modal.close(); };
document.addEventListener('keydown', event => {
  if (!modal.open && !event.target.closest('.gallery')) return;
  if (event.key === 'ArrowLeft') show(index - 1);
  if (event.key === 'ArrowRight') show(index + 1);
});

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
const translations = Array.from(document.querySelectorAll('[data-ko]'), el => [el,el.textContent]);
function language(korean) {
  ko = korean;
  document.documentElement.lang = ko ? 'ko' : 'en';
  for (const [el,en] of translations) el.textContent = choose(en,el.dataset.ko);
  for (const el of document.querySelectorAll('.instructions')) el.hidden = el.lang !== document.documentElement.lang;
  for (const el of document.querySelectorAll('#language button')) el.setAttribute('aria-pressed', el.lang === document.documentElement.lang);
  $('#docs').href = repo + choose('README.en.md','README.ko.md');
  $('#copy').ariaLabel = choose('Copy command','명령 복사');
  $('#prev').ariaLabel = choose('Previous','이전 작품');
  $('#next').ariaLabel = choose('Next','다음 작품');
  $('#close').ariaLabel = choose('Close','닫기');
  selectClient(client);
  show(index);
}
for (const button of document.querySelectorAll('#language button')) {
  button.onclick = () => {
    language(button.lang === 'ko');
    history.replaceState(null, '', '?lang=' + button.lang + location.hash);
  };
}
language(ko);

const viewer = $('#viewer');
const canvas = $('#orbit');
const modelButtons = Array.from(viewer.querySelectorAll('[data-model]'));
let engine;
let requestId = 0;
function viewerUnavailable() {
  engine?.suspend();
  $('#load3d').textContent = choose(
    '3D could not load. Check WebGL and your connection, or close this window to view the renders.',
    '3D를 불러오지 못했습니다. WebGL과 연결 상태를 확인하거나 창을 닫아 렌더를 보세요.'
  );
}
async function openModel(name) {
  engine?.suspend();
  const id = ++requestId;
  viewer.dataset.current = name;
  for (const button of modelButtons) button.setAttribute('aria-pressed', button.dataset.model === name);
  $('#load3d').textContent = choose('Loading 3D model…', '3D 모델을 불러오는 중…');
  try {
    const {createViewer} = await import('./viewer.bundle.js');
    if (id !== requestId) return;
    engine ??= createViewer(canvas);
    const object = await engine.load(name);
    if (id !== requestId || !viewer.open) return;
    engine.display(object);
    canvas.ariaLabel = name === 'desk' ? choose('Oak desk', '오크 책상') : 'AVERA R3';
    $('#load3d').textContent = '';
    canvas.focus({preventScroll:true});
  } catch (error) {
    if (id === requestId) viewerUnavailable();
    console.error(error);
  }
}
$('#open3d').onclick = () => {
  $('#exit3d').ariaLabel = choose('Close', '닫기');
  $('#plus').ariaLabel = choose('Zoom in', '확대');
  $('#minus').ariaLabel = choose('Zoom out', '축소');
  viewer.showModal();
  openModel(index === 0 ? 'avera' : 'desk');
};
for (const button of modelButtons) button.onclick = () => openModel(button.dataset.model);
$('#exit3d').onclick = () => viewer.close();
viewer.onclose = () => { ++requestId; engine?.suspend(); };
viewer.onclick = event => { if (event.target === viewer) viewer.close(); };
canvas.addEventListener('webglcontextlost', viewerUnavailable);
canvas.addEventListener('webglcontextrestored', () => {
  if (viewer.open) openModel(viewer.dataset.current);
});
$('#plus').onclick = () => engine.zoom(.8);
$('#minus').onclick = () => engine.zoom(1.25);
$('#home3d').onclick = () => engine.reset();

// A direct link opens the selected model without changing the default gallery.
const initialModel = new URLSearchParams(location.search).get('model');
if (initialModel === 'avera' || initialModel === 'desk') {
  show(initialModel === 'desk' ? 1 : 0);
  $('#open3d').click();
}
