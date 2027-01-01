// Run only against the disposable loopback room created by run_reconnect.py.
const assert = require('node:assert/strict');

module.exports = async function lifecycle(browser, me, guest) {
  const base = new URL(me).origin;
  assert.equal(new URL(base).hostname,'127.0.0.1');
  const errors = [];
  const page = await browser.newPage({viewport:{width:320,height:568},hasTouch:true,isMobile:true});
  page.setDefaultTimeout(6000);
  page.on('pageerror',e=>errors.push(e.message));
  await page.addInitScript(()=>{
    Object.defineProperty(window,'localStorage',{get(){throw new DOMException('Blocked','SecurityError');}});
    window.requests = [];
    const input = new AudioContext().createMediaStreamDestination();
    MediaDevices.prototype.getUserMedia = async options => {
      window.requests.push(options);
      if (options.video || window.denied) throw new DOMException('Denied','NotAllowedError');
      const track = window.track = input.stream.getAudioTracks()[0].clone();
      if (window.requests.length === 1) await new Promise(resolve => {window.grant=resolve;});
      return new MediaStream([track]);
    };
  });
  await page.goto(base);
  await page.waitForSelector('#own');
  await page.goto(guest);
  await page.waitForFunction(()=>window.grant);
  assert.equal(await page.evaluate(()=>window.requests[0].video),false);
  await page.click('#cancelJoin');
  await page.evaluate(()=>window.grant());
  await page.waitForFunction(()=>window.track.readyState === 'ended');
  assert.equal(await page.isVisible('#stage'),false);
  await page.evaluate(()=>{window.denied=true;});
  await page.tap('#voice');
  await page.waitForSelector('#help');
  assert.equal(await page.isEnabled('#voice'),true);
  await page.evaluate(()=>{window.denied=false;});
  await page.tap('#voice');
  await page.waitForSelector('#stage');
  await page.waitForFunction(()=>document.querySelector('#status').textContent==='കാത്തിരിക്കുന്നു');
  // Device lost while the page remains visible.
  await page.evaluate(()=>window.track.stop());
  await page.waitForFunction(()=>window.requests.length===4 && window.track.readyState==='live');
  await page.tap('#mic');
  await page.evaluate(()=>window.track.stop());
  await page.waitForTimeout(600);
  assert.equal(await page.evaluate(()=>window.requests.length),4,'reopened a muted mic');
  await page.tap('#mutedNote');
  await page.waitForFunction(()=>window.requests.length===5 && window.track.enabled);
  for (const [width,height] of [[320,568],[568,320],[390,844]]) {
    await page.setViewportSize({width,height});
    await page.tap('#more');
    const done = await page.locator('#sheetClose').boundingBox();
    assert.ok(done.y+done.height <= height,'Done clipped at '+height);
    await page.tap('#sheetClose');
    for (const id of ['mic','more','hang']) {
      const b = await page.locator('#'+id).boundingBox();
      assert.ok(b.x>=0 && b.y>=0 && b.width>=48 && b.height>=48 &&
        b.x+b.width<=width && b.y+b.height<=height,'control does not fit '+width+': '+id);
    }
  }
  async function hangUp() {
    await page.tap('#hang');
    await page.tap('#stay');
    assert.ok(await page.isVisible('#stage'));
    await page.tap('#hang');
    await page.tap('#endYes');
    await page.waitForSelector('#lobby');
    assert.equal(await page.evaluate(()=>window.track.readyState),'ended');
  }
  await hangUp();
  for (let i=0; i<3; i++) {
    await page.tap('#voice');
    await page.waitForSelector('#stage');
    await page.waitForFunction(()=>document.querySelector('#status').textContent==='കാത്തിരിക്കുന്നു');
    await hangUp();
  }
  // An embedded browser must not ask for access in the background.
  const embedded = await browser.newPage({userAgent:'WhatsApp'});
  await embedded.addInitScript(()=>{
    window.calls=0;
    MediaDevices.prototype.getUserMedia=async()=>{window.calls++;throw Error('unexpected mic request');};
  });
  await embedded.goto(guest);
  await embedded.waitForSelector('#copyLink');
  assert.equal(await embedded.evaluate(()=>window.calls),0);
  await embedded.close();
  // Sound can require a gesture even after permission to capture the mic.
  // A stalled audio clock is not itself evidence of a failed mic.
  await page.evaluate(()=>{
    document.querySelector('#output').autoplay=false;
    window.AudioContext = class extends AudioContext {
      constructor(...args) {
        super(...args);
        this.suspend();
      }
    };
    const resume = AudioContext.prototype.resume;
    AudioContext.prototype.resume = function(){
      if (!window.enableSound) return Promise.reject(new DOMException('Blocked','NotAllowedError'));
      return resume.call(this);
    };
    const play = HTMLMediaElement.prototype.play;
    HTMLMediaElement.prototype.play = function(){
      if (!window.enableSound) return Promise.reject(new DOMException('Blocked','NotAllowedError'));
      return play.call(this);
    };
  });
  await page.tap('#voice');
  await page.waitForSelector('#restore');
  await page.waitForTimeout(2100);
  const captures = await page.evaluate(()=>{window.enableSound=true;return window.requests.length;});
  await page.tap('#restore');
  await page.waitForSelector('#restore',{state:'hidden'});
  assert.equal(await page.evaluate(()=>window.requests.length),captures);
  // A different invitation changes only the URL fragment. It must still
  // release the first call and initialize the new role.
  await page.goto(me);
  await page.waitForSelector('html[lang=en] #join');
  await page.click('#join');
  await page.waitForSelector('#stage');
  assert.equal(await page.evaluate(()=>window.requests.length),2,'missing camera to mic fallback');
  await hangUp();
  await page.close();
  assert.deepEqual(errors,[]);
  console.log('Permission cancellation, denied access, mic recovery, small controls and repeated calls passed');
};
