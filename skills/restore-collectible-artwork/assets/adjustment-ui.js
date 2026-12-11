/* Fixed offline viewer. A is prepared source; B immutable master; C computed from B. */
'use strict';
const core = ArtworkColor, $ = id => document.getElementById(id);
const payload = JSON.parse($('artwork-data').textContent), small = payload.preview;
const canvas = $('preview'), sourceCanvas = $('source-preview'), stage = $('stage');
const context = canvas.getContext('2d'), compare = $('compare'), status = $('status');
let master, originalPreview, ready = false, values = core.settings(), comparing = false, scheduled = 0;
let split = 50, zoom = 1, panX = 0, panY = 0, dragging = null, holding = null;
const clamp = (x, min, max) => Math.max(min, Math.min(max, x));
$('size').textContent = payload.width + ' × ' + payload.height + ' px';
if (payload.source) {
  const copy = payload.source.copy;
  $('download-source').hidden = false;
  $('download-source').href = 'data:' + copy.mime + ';base64,' + copy.data;
  $('download-source').download = copy.name;
  $('split-control').hidden = false;
}
async function imagePixels(url, width, height) {
  const image = new Image();
  image.src = url;
  await image.decode();
  const surface = document.createElement('canvas');
  if (image.naturalWidth !== width || image.naturalHeight !== height) throw new Error('图像尺寸不一致');
  surface.width = width; surface.height = height;
  const brush = surface.getContext('2d', { willReadFrequently: true });
  if (!brush) throw new Error('浏览器无法读取图像像素');
  brush.drawImage(image, 0, 0);
  return brush.getImageData(0, 0, width, height).data;
}
function previewPixels(entry) {
  return imagePixels('data:' + entry.mime + ';base64,' + entry.data, entry.width, entry.height);
}
function sync() {
  for (const [key, number] of Object.entries(values)) {
    $(key).value = number;
    $(key + '-value').textContent = (number > 0 ? '+' : '') + number + (key === 'hue' ? '°' : '');
  }
}
function layout() {
  const box = stage.getBoundingClientRect();
  if (!box.width || !box.height) return;
  const fit = Math.min((box.width - 24) / small.width, (box.height - 24) / small.height);
  const w = small.width * fit * zoom, h = small.height * fit * zoom;
  panX = clamp(panX, -Math.max(0, (w - box.width) / 2), Math.max(0, (w - box.width) / 2));
  panY = clamp(panY, -Math.max(0, (h - box.height) / 2), Math.max(0, (h - box.height) / 2));
  const left = (box.width - w) / 2 + panX, top = (box.height - h) / 2 + panY;
  $('world').style.width = small.width + 'px'; $('world').style.height = small.height + 'px';
  $('world').style.transform = 'translate(' + left + 'px,' + top + 'px) scale(' + fit * zoom + ')';
  const boundary = clamp((box.width * split / 100 - left) / w * 100, 0, 100);
  sourceCanvas.style.clipPath = 'inset(0 ' + (100 - boundary) + '% 0 0)';
  sourceCanvas.hidden = !payload.source || comparing;
  $('divider').hidden = !payload.source || comparing;
  $('source-badge').hidden = !payload.source || comparing;
  $('divider').style.left = split + '%';
  $('split').value = split;
  $('zoom-value').textContent = Math.round(zoom * 100) + '%';
  canvas.dataset.viewState = JSON.stringify({split, zoom, panX, panY});
}
function render() {
  if (!ready) return;
  context.putImageData(new ImageData(comparing ? new Uint8ClampedArray(originalPreview) : core.adjust(originalPreview, values), small.width, small.height), 0, 0);
  $('view-label').textContent = comparing ? '松开，回到当前成品' : payload.source ? '拖动分割线，对比原图与成品' : '未附原图，仅调色前后对比';
  $('current-badge').textContent = comparing || core.neutral(values) ? '还原初版 · 未调色' : '当前成品';
  compare.setAttribute('aria-pressed', String(comparing));
  canvas.dataset.settings = JSON.stringify(values); canvas.dataset.view = comparing ? 'initial' : 'adjusted';
  layout();
}
function releaseHold() { holding = null; comparing = false; render(); }
compare.addEventListener('pointerdown', event => {
  if (!ready || event.button !== 0 || holding !== null) return;
  event.preventDefault(); holding = event.pointerId; compare.setPointerCapture(event.pointerId);
  comparing = true; render();
});
for (const type of ['pointerup', 'pointercancel', 'lostpointercapture']) compare.addEventListener(type, event => {
  if (holding === event.pointerId) releaseHold();
});
compare.addEventListener('keydown', event => {
  if (ready && [' ', 'Enter'].includes(event.key)) { event.preventDefault(); comparing = true; render(); }
});
compare.addEventListener('keyup', event => {
  if ([' ', 'Enter'].includes(event.key)) { event.preventDefault(); releaseHold(); }
});
compare.addEventListener('blur', releaseHold);
window.addEventListener('blur', () => { dragging = null; releaseHold(); });
document.addEventListener('visibilitychange', () => { if (document.hidden) { dragging = null; releaseHold(); } });
for (const key of Object.keys(values)) $(key).addEventListener('input', event => {
  values = core.settings({...values, [key]: Number(event.target.value)});
  sync(); cancelAnimationFrame(scheduled); scheduled = requestAnimationFrame(render);
});
$('split').addEventListener('input', event => { split = clamp(Number(event.target.value), 0, 100); layout(); });
function splitAt(event) {
  const box = stage.getBoundingClientRect();
  split = clamp((event.clientX - box.left) / box.width * 100, 0, 100); layout();
}
$('divider').addEventListener('pointerdown', event => {
  if (event.button !== 0 || !ready) return;
  event.preventDefault(); event.stopPropagation(); $('divider').setPointerCapture(event.pointerId);
  dragging = {type:'split', id:event.pointerId}; splitAt(event);
});
$('divider').addEventListener('pointermove', event => { if (dragging?.type === 'split' && dragging.id === event.pointerId) splitAt(event); });
stage.addEventListener('pointerdown', event => {
  if (event.button !== 0 || !ready || zoom <= 1 || dragging) return;
  event.preventDefault(); stage.setPointerCapture(event.pointerId);
  dragging = {type:'pan', id:event.pointerId, x:event.clientX, y:event.clientY, px:panX, py:panY};
});
stage.addEventListener('pointermove', event => {
  if (dragging?.type !== 'pan' || dragging.id !== event.pointerId) return;
  panX = dragging.px + event.clientX - dragging.x; panY = dragging.py + event.clientY - dragging.y; layout();
});
for (const element of [stage, $('divider')]) for (const type of ['pointerup', 'pointercancel', 'lostpointercapture'])
  element.addEventListener(type, event => { if (dragging?.id === event.pointerId) dragging = null; });
function setZoom(value) { zoom = clamp(value, 1, 5); layout(); }
$('zoom-in').addEventListener('click', () => setZoom(zoom * 1.25));
$('zoom-out').addEventListener('click', () => setZoom(zoom / 1.25));
$('fit').addEventListener('click', () => { zoom = 1; panX = panY = 0; layout(); });
stage.addEventListener('wheel', event => {
  if (!ready) return; event.preventDefault(); setZoom(zoom * Math.exp(-event.deltaY * .002));
}, {passive:false});
new ResizeObserver(layout).observe(stage);
function download(blob, name) {
  const url = URL.createObjectURL(blob), link = document.createElement('a');
  link.href = url; link.download = name; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
}
$('reset').addEventListener('click', () => { values = core.settings(); sync(); render(); status.textContent = '已恢复默认颜色，查看位置保留。'; });
async function decodeMaster() {
  const bytes = core.fromBase64(payload.png);
  try {
    const decoded = await core.decodePng(bytes);
    if (decoded.width !== payload.width || decoded.height !== payload.height) throw new Error('初版尺寸不一致');
    return decoded.rgba;
  } catch (error) {
    if (!(error instanceof core.UnsupportedPngEncoding)) throw error;
    const url = URL.createObjectURL(new Blob([bytes], {type:'image/png'}));
    try {
      return await imagePixels(url, payload.width, payload.height);
    } finally {
      URL.revokeObjectURL(url);
    }
  }
}
async function masterPixels() {
  master ??= decodeMaster();
  try {
    return await master;
  } catch (error) {
    master = undefined;
    throw error;
  }
}
async function currentBlob(snapshot) {
  if (core.neutral(snapshot)) return new Blob([core.fromBase64(payload.png)], {type:'image/png'});
  const pixels = await masterPixels();
  if (pixels.length !== payload.width * payload.height * 4) throw new Error('初版数据不完整');
  return core.png(payload.width, payload.height, core.exportPixels(pixels, snapshot));
}
$('download').addEventListener('click', async () => {
  const snapshot = core.settings(values); // Export C even while the user holds B.
  $('download').disabled = true; status.textContent = '正在按原尺寸导出…';
  try {
    download(await currentBlob(snapshot), 'artwork-adjusted.png');
    status.textContent = '已导出 ' + payload.width + ' × ' + payload.height + ' PNG。';
  } catch (error) { status.textContent = '导出失败：' + error.message + '。可恢复默认颜色后下载还原图。'; }
  finally { $('download').disabled = false; }
});
$('view-full').addEventListener('click', async () => {
  const snapshot = core.settings(values);
  // Open synchronously within the gesture, before async PNG encoding, to avoid popup blocking.
  const popup = window.open('about:blank', '_blank');
  if (!popup) { status.textContent = '新标签页被浏览器拦截，请允许弹出窗口后重试。'; return; }
  popup.opener = null;
  popup.document.title = '正在准备高清成品';
  popup.document.body.textContent = '正在准备高清成品…';
  $('view-full').disabled = true;
  let url;
  try {
    const blob = await currentBlob(snapshot);
    if (popup.closed) return;
    url = URL.createObjectURL(blob);
    popup.location.replace(url);
    // Retain the file URL while that image tab is open, including for browser save/zoom.
    const timer = setInterval(() => {
      if (popup.closed) { URL.revokeObjectURL(url); clearInterval(timer); }
    }, 30000);
    status.textContent = '已在新标签页打开 ' + payload.width + ' × ' + payload.height + ' 当前成品。';
  } catch (error) {
    if (url) URL.revokeObjectURL(url);
    popup.close();
    status.textContent = '查看失败：' + error.message;
  } finally { $('view-full').disabled = false; }
});
$('save-settings').addEventListener('click', () => {
  download(new Blob([JSON.stringify({version:1, master_sha256:payload.sha256, settings:values}, null, 2)], {type:'application/json'}), 'artwork-adjustments.json');
  status.textContent = '已保存调色参数；重新打开页面时可载入。';
});
$('load-settings').addEventListener('click', () => $('settings-file').click());
$('settings-file').addEventListener('change', async event => {
  const file = event.target.files[0]; if (!file) return;
  try {
    const record = JSON.parse(await file.text());
    if (record.master_sha256 && record.master_sha256 !== payload.sha256) throw new Error('这组参数属于另一张初版');
    values = core.settings(record.settings ?? record); sync(); render(); status.textContent = '已载入调色参数。';
  } catch (error) { status.textContent = '未载入参数：' + error.message; }
  event.target.value = '';
});
Promise.all([previewPixels(small), payload.source ? previewPixels(payload.source.preview) : null]).then(([pixels, source]) => {
  if (pixels.length !== small.width * small.height * 4 || source && source.length !== pixels.length) throw new Error('预览数据不完整');
  originalPreview = pixels; canvas.width = sourceCanvas.width = small.width; canvas.height = sourceCanvas.height = small.height;
  if (source) sourceCanvas.getContext('2d').putImageData(new ImageData(source, small.width, small.height), 0, 0);
  ready = true; document.querySelectorAll('button,input[type=range]').forEach(element => { element.disabled = false; });
  sync(); render(); status.textContent = '下载保留原尺寸。页面可离线使用，刷新会恢复默认颜色。';
 }).catch(error => {
  $('download').disabled = false; $('view-full').disabled = false;
  status.textContent = '此浏览器暂不支持调色；仍可查看或下载未调色成品。' + error.message;
});
