/* Optional one-pass real-browser check. Run manually with PLAYWRIGHT_MODULE and demo HTML. */
const fs=require('node:fs'), path=require('node:path'), assert=require('node:assert/strict');
const {pathToFileURL}=require('node:url');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE || 'playwright');
(async()=>{
  const browser=await chromium.launch({headless:true, ...(process.env.CHROME_EXECUTABLE ? {executablePath:process.env.CHROME_EXECUTABLE} : {})});
  try {
    const output=process.argv[3]; fs.mkdirSync(output,{recursive:true});
    const errors=[];
    const page=await browser.newPage({viewport:{width:1280,height:1000}});
    page.on('pageerror',error=>errors.push(String(error)));
    await page.goto(pathToFileURL(path.resolve(process.argv[2])).href);
    await page.locator('#compare').waitFor({state:'visible'});
    await page.waitForFunction(()=>!document.getElementById('compare').disabled);
    await page.screenshot({path:path.join(output,'desktop.png'),fullPage:true});
    const divider=await page.locator('#divider').boundingBox();
    await page.mouse.move(divider.x+divider.width/2,divider.y+divider.height/2);
    await page.mouse.down(); await page.mouse.move(divider.x-95,divider.y+divider.height/2); await page.mouse.up();
    await page.locator('#brightness').focus();
    await page.keyboard.press('Home'); await page.keyboard.press('ArrowRight');
    await page.keyboard.press('End'); await page.keyboard.press('ArrowLeft');
    // Use a modest final value through the standard input event; range keyboard path exercised above.
    await page.locator('#brightness').evaluate(el=>{el.value=20;el.dispatchEvent(new Event('input',{bubbles:true}));});
    await page.waitForFunction(()=>JSON.parse(document.getElementById('preview').dataset.settings).brightness===20);
    await page.locator('#zoom-in').click();
    const before=await page.locator('#preview').evaluate(el=>({...el.dataset}));
    const hold=await page.locator('#compare').boundingBox();
    await page.mouse.move(hold.x+20,hold.y+15); await page.mouse.down();
    assert.equal(await page.locator('#preview').getAttribute('data-view'),'initial');
    assert.equal(await page.locator('#preview').getAttribute('data-view-state'),before.viewState);
    await page.mouse.up();
    assert.equal(await page.locator('#preview').getAttribute('data-view'),'adjusted');
    assert.equal(await page.locator('#preview').getAttribute('data-settings'),before.settings);
    const downloading=page.waitForEvent('download'); await page.locator('#download').click();
    const download=await downloading; await download.saveAs(path.join(output,'desktop-adjusted.png'));
    const png=fs.readFileSync(path.join(output,'desktop-adjusted.png'));
    assert.equal(png.readUInt32BE(16),1080); assert.equal(png.readUInt32BE(20),1700);
    const opening=page.waitForEvent('popup'); await page.locator('#view-full').click();
    const full=await opening;
    await full.waitForURL(/^blob:/);
    await full.waitForFunction(()=>document.querySelector('img')?.naturalWidth===1080);
    assert.equal(await full.locator('img').evaluate(img=>img.naturalHeight),1700);
    const rendered=await page.evaluate(async url=>Array.from(new Uint8Array(await (await fetch(url)).arrayBuffer())),full.url());
    assert.deepEqual(Buffer.from(rendered),png,'New image tab must exactly match the current full-size PNG');
    await full.close();

    await page.locator('#reset').click(); await page.locator('#fit').click();
    const context=await browser.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true,deviceScaleFactor:1});
    const mobile=await context.newPage(); mobile.on('pageerror',error=>errors.push(String(error)));
    await mobile.goto(pathToFileURL(path.resolve(process.argv[2])).href);
    await mobile.waitForFunction(()=>!document.getElementById('compare').disabled);
    assert.equal(await mobile.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),true,'Mobile has no horizontal overflow');
    await mobile.screenshot({path:path.join(output,'mobile.png'),fullPage:true});
    await mobile.locator('#zoom-in').tap();
    const current=await mobile.locator('#preview').getAttribute('data-view-state');
    const btn=await mobile.locator('#compare').boundingBox();
    const cdp=await context.newCDPSession(mobile);
    await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:btn.x+15,y:btn.y+15}]});
    assert.equal(await mobile.locator('#preview').getAttribute('data-view'),'initial');
    await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
    assert.equal(await mobile.locator('#preview').getAttribute('data-view'),'adjusted');
    assert.equal(await mobile.locator('#preview').getAttribute('data-view-state'),current);
    assert.deepEqual(errors,[]);
    fs.writeFileSync(path.join(output,'browser-report.json'),JSON.stringify({
      browser:await browser.version(),file_url_offline:true,desktop:[1280,1000],mobile_emulation:[390,844],
      slider_hold_zoom_download:true,new_tab_current_full_png:true,touch_hold:true,export:[1080,1700],page_errors:errors,
      limits:'Chromium and mobile emulation only; not physical devices or host HTML renderers.'
    },null,2));
    console.log('Chromium offline desktop + mobile emulation smoke passed');
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});
