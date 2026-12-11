/* Execute shipped handlers against a DOM adapter; this is not browser/visual certification. */
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const page = fs.readFileSync(process.argv[2], 'utf8');
const scripts = [...page.matchAll(/<script([^>]*)>([\s\S]*?)<\/script>/g)];
const payload = JSON.parse(scripts.find(s => s[1].includes('application/json'))[2]);
const ids = [...page.matchAll(/\bid="([^"]+)"/g)].map(m => m[1]);
const blobs = new Map(), downloads = [];
let painted, sourcePainted;
function element(id) {
  return {id, value:'0', dataset:{}, style:{}, disabled:true, hidden:false, listeners:{}, textContent:'',
    addEventListener(name, callback) { (this.listeners[name] ??= []).push(callback); },
    setAttribute(name, value) { this[name] = value; },
    click() { if (this.href) downloads.push({name:this.download, blob:blobs.get(this.href)}); },
    getContext() { return {
      putImageData(image) { if (id === 'preview') painted = image.data; else sourcePainted = image.data; },
      drawImage() {},
      getImageData() { return {data:new Uint8ClampedArray(payload.preview.width * payload.preview.height * 4).fill(120)}; },
    }; },
    getBoundingClientRect() { return {left:10, top:20, width:600, height:500}; },
    setPointerCapture(id) { this.capture = id; },
  };
}
const elements = Object.fromEntries(ids.map(id => [id, element(id)]));
elements['artwork-data'].textContent = JSON.stringify(payload);
const doc = Object.assign(element('document'), {
  querySelector(s) { return elements[s.slice(1)]; }, getElementById(id) { return elements[id]; },
  querySelectorAll() { return Object.values(elements); }, createElement() { return element('link'); },
});
const win = element('window'), popups = [];
win.open = () => {
  const popup = {closed:false, opener:win, document:{body:{}}, location:{replace(url){this.url=url;}},
    close(){this.closed=true;}};
  popups.push(popup); return popup;
};
const sandbox = {
  console, Blob, Response, TextEncoder, TextDecoder, CompressionStream, DecompressionStream, atob,
  Image:class { constructor() { this.naturalWidth=payload.preview.width; this.naturalHeight=payload.preview.height; } async decode() {} },
  Uint8Array, Uint8ClampedArray, DataView, ImageData:class { constructor(data) { this.data=data; } },
  URL:{createObjectURL(blob) { const key='blob:'+blobs.size; blobs.set(key,blob); return key; }, revokeObjectURL(){}},
  setTimeout(callback) { callback(); }, setInterval() { return 1; }, clearInterval() {}, requestAnimationFrame(callback) { callback(); return 1; }, cancelAnimationFrame(){},
  ResizeObserver:class { constructor(callback) { this.callback=callback; } observe() { this.callback(); } },
  document:doc, window:win,
};
vm.createContext(sandbox);
for (const script of scripts.filter(s => !s[1].includes('application/json'))) vm.runInContext(script[2], sandbox);
async function fire(el, name, props={}) {
  el = typeof el === 'string' ? elements[el] : el;
  const event = {target:el, pointerId:1, button:0, clientX:310, clientY:270, preventDefault(){}, stopPropagation(){}, ...props};
  for (const callback of el.listeners[name] ?? []) await callback(event);
}
const view = () => JSON.parse(elements.preview.dataset.viewState);
(async () => {
  for (let i=0;i<100&&!painted;i++) await new Promise(resolve => setTimeout(resolve,10));
  assert.ok(painted, 'Initial B renders');
  const initial=Buffer.from(painted), core=sandbox.ArtworkColor;
  assert.equal(elements['download-initial'],undefined);
  if (payload.source) {
    assert.ok(sourcePainted);
    assert.equal(elements['source-preview'].hidden,false);
    assert.equal(elements['download-source'].download,payload.source.copy.name);
    assert.deepEqual(Buffer.from(elements['download-source'].href.split(',')[1],'base64'),Buffer.from(payload.source.copy.data,'base64'));
  } else {
    assert.equal(elements['source-preview'].hidden,true);
    assert.match(elements['view-label'].textContent,/未附原图/);
  }
  await fire('brightness','input',{target:{value:'35'}});
  const adjusted=Buffer.from(painted); assert.notDeepEqual(adjusted,initial);
  await fire('split','input',{target:{value:'23'}});
  await fire('zoom-in','click'); await fire('zoom-in','click');
  await fire('stage','pointerdown',{pointerType:'touch',clientX:300,clientY:250});
  await fire('stage','pointermove',{pointerType:'touch',clientX:340,clientY:290});
  await fire('stage','pointerup',{pointerType:'touch'});
  const savedView=elements.preview.dataset.viewState, savedSettings=elements.preview.dataset.settings;
  await fire('compare','pointerdown',{pointerType:'touch'});
  assert.deepEqual(Buffer.from(painted),initial);
  assert.equal(elements['source-preview'].hidden,true);
  assert.equal(elements.divider.hidden,true);
  assert.equal(elements.preview.dataset.viewState,savedView);
  assert.equal(elements.preview.dataset.settings,savedSettings);
  await fire('download','click');
  fs.writeFileSync(process.argv[3],Buffer.from(await downloads.at(-1).blob.arrayBuffer()));
  fs.writeFileSync(process.argv[4],adjusted);
  const out=Buffer.from(await downloads.at(-1).blob.arrayBuffer());
  assert.equal(out.readUInt32BE(16),payload.width,'Export is full width even for reduced preview');
  assert.equal(out.readUInt32BE(20),payload.height,'Export is full height');
  await fire('view-full','click');
  assert.equal(popups.at(-1).opener,null);
  assert.deepEqual(Buffer.from(await blobs.get(popups.at(-1).location.url).arrayBuffer()),out,'New tab uses full current C even while holding B');
  assert.equal(elements.preview.dataset.viewState,savedView);
  const open=win.open; win.open=()=>null;
  await fire('view-full','click'); assert.match(elements.status.textContent,/拦截/); win.open=open;

  await fire('compare','pointerup',{pointerType:'touch'});
  assert.deepEqual(Buffer.from(painted),adjusted);
  assert.equal(elements.preview.dataset.viewState,savedView);
  assert.equal(elements['source-preview'].hidden,!payload.source);
  for (const release of ['pointercancel','lostpointercapture']) {
    await fire('compare','pointerdown'); await fire('compare',release);
    assert.deepEqual(Buffer.from(painted),adjusted);
  }
  await fire('compare','keydown',{key:' '}); assert.deepEqual(Buffer.from(painted),initial);
  await fire('compare','keyup',{key:' '}); assert.deepEqual(Buffer.from(painted),adjusted);
  await fire('compare','pointerdown'); await fire(win,'blur'); assert.deepEqual(Buffer.from(painted),adjusted);
  await fire('compare','pointerdown'); doc.hidden=true; await fire(doc,'visibilitychange');
  assert.deepEqual(Buffer.from(painted),adjusted); doc.hidden=false;
  await fire('divider','pointerdown',{clientX:160});
  await fire('divider','pointermove',{clientX:460});
  await fire('divider','pointerup');
  assert.equal(view().split,75);
  const clip=elements['source-preview'].style.clipPath; assert.match(clip,/inset/);
  await fire('stage','wheel',{deltaY:-100}); assert.ok(view().zoom>1.56);
  await fire('reset','click');
  assert.deepEqual(Buffer.from(painted),initial);
  assert.equal(view().split,75,'Color reset preserves split');
  assert.ok(view().zoom>1,'Color reset preserves zoom');
  await fire('download','click');
  assert.deepEqual(Buffer.from(await downloads.at(-1).blob.arrayBuffer()),Buffer.from(payload.png,'base64'));
  await fire('view-full','click');
  assert.deepEqual(Buffer.from(await blobs.get(popups.at(-1).location.url).arrayBuffer()),Buffer.from(payload.png,'base64'),'Neutral viewer is exact B');

  await fire('fit','click'); assert.equal(view().zoom,1); assert.equal(view().panX,0);
  await fire('settings-file','change',{target:{value:'x',files:[{text:async()=>JSON.stringify({master_sha256:'wrong',settings:{brightness:20}})}]}});
  assert.match(elements.status.textContent,/另一张初版/);
  assert.deepEqual(Buffer.from(painted),initial);
  assert.throws(()=>core.settings({hue:null}));
  assert.throws(()=>core.settings(JSON.parse('{"__proto__":0}')));
  console.log('Shipped handlers: slider, touch/pan, zoom, hold/release/cancel/keyboard/blur, reset, full PNG export, source download passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
