// Drops real connections during a call. The runner simulates the translator.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const readline = require('node:readline').createInterface({input:process.stdin});
const [,,me,guest] = process.argv;
const replies = readline[Symbol.asyncIterator]();
const ask = async command => { console.log('>' + command); return (await replies.next()).value; };
(async()=>{
  const browser = await chromium.launch({args:['--autoplay-policy=no-user-gesture-required','--use-fake-ui-for-media-stream','--use-fake-device-for-media-stream']});
  try {
    await require('./lifecycle.cjs')(browser,me,guest);
    const pages = [];
    for (const link of [me,guest]) {
      const page = await (await browser.newContext({viewport:{width:390,height:844}})).newPage();
      page.setDefaultTimeout(9000);
      await page.addInitScript(()=>{
        // Simulate a failed initial connection, then a half-open socket with
        // no inbound messages, without replacing the encryption or transport.
        window.attempts = 0;
        window.WebSocket = class extends WebSocket {
          constructor(...args) {
            super(...args);
            const first = ++window.attempts === 1;
            this.addEventListener('message',event=>{
              if (first || window.stalled) event.stopImmediatePropagation();
              if (first) this.close(4002);
            });
          }
        };
        const audio = new AudioContext(), out = audio.createMediaStreamDestination();
        MediaDevices.prototype.getUserMedia = async options => {
          if (options.video) {
            const canvas = document.createElement('canvas');
            canvas.width = canvas.height = 128;
            const stream = canvas.captureStream(10);
            const ctx = canvas.getContext('2d');
            const track = window.camera = stream.getVideoTracks()[0];
            const paint = () => {
              ctx.fillRect(0,0,128,128);
              if (track.readyState === 'live') requestAnimationFrame(paint);
            };
            paint();
            return stream;
          }
          await audio.resume();
          return new MediaStream(out.stream.getAudioTracks().map(t=>t.clone()));
        };
        const noise = audio.createBuffer(1,audio.sampleRate*2,audio.sampleRate);
        noise.getChannelData(0).forEach((_,i,a)=>{a[i]=Math.random()*0.5-0.25;});
        window.talk = on => {
          window.source?.stop(); window.source=null;
          if (on) { const s=window.source=audio.createBufferSource(); s.buffer=noise; s.loop=true; s.connect(out); s.start(); }
        };
      });
      await page.goto(link);
      if (link === me) await page.click('#voice');
      await page.waitForSelector('#stage');
      if (link === guest) await page.click('#more');
      await page.click('#cc');
      if (link === guest) await page.click('#sheetClose');
      pages.push(page);
    }
    const [caller,other] = pages;
    const connected = page => page.waitForFunction(()=>document.querySelector('#stage').dataset.link==='good' &&
      document.querySelector('#waiting') && document.querySelector('#status').textContent.match(/Connected|കണക്റ്റായി/));
    await Promise.all(pages.map(connected));

    for (const page of pages) assert.equal(await page.evaluate(()=>window.attempts),2);
    console.log('Initial socket errors recovered automatically');

    // A slow self-preview must not prevent the caller from turning video off.
    await caller.evaluate(()=>{
      const video = document.querySelector('#self'), play=video.play.bind(video);
      video.play=async()=>{
        await play();
        await new Promise(resolve=>{window.resumeVideo=resolve;});
      };
    });
    await caller.click('#cam');
    await caller.waitForFunction(()=>window.resumeVideo);
    await caller.click('#cam');
    assert.equal(await caller.evaluate(()=>window.camera.readyState),'ended');
    await caller.evaluate(()=>{
      window.resumeVideo();
      delete document.querySelector('#self').play;
      const read = Blob.prototype.arrayBuffer;
      Blob.prototype.arrayBuffer = async function(){
        const bytes = await read.call(this);
        if (this.type==='image/jpeg') {
          Blob.prototype.arrayBuffer = read;
          await new Promise(resolve=>{window.finishFrame=resolve;});
        }
        return bytes;
      };
    });
    await caller.click('#cam');
    await caller.waitForFunction(()=>window.finishFrame);
    await caller.click('#cam');
    await caller.evaluate(()=>window.finishFrame());
    await other.waitForTimeout(500);
    assert.equal(await other.isVisible('#remote'),false,'late JPEG restored the camera');
    console.log('Camera shut down during both preview startup and a pending frame');

    await other.evaluate(()=>{window.stalled=true;});
    await other.waitForSelector('#stage[data-link=weak]');
    await other.waitForSelector('#stage[data-link=lost]');
    await other.evaluate(()=>{window.stalled=false;});
    await Promise.all(pages.map(connected));
    console.log('A half-open socket showed a weak connection and recovered');

    await ask('drop guest');
    await other.waitForSelector('#stage[data-link=lost]');
    assert.equal(await other.isVisible('#lobby'),false,'sent back to the start');
    await Promise.all(pages.map(connected));
    console.log('Dropped caller returned without touching anything');

    await ask('drop guest');
    await ask('reply guest');
    await other.waitForSelector('#speech:not(:empty)');
    console.log('Reply sent during the gap was played after it');
    await other.waitForSelector('#interrupt',{state:'hidden'});

    await ask('drop me');
    await Promise.all(pages.map(connected));

    await caller.evaluate(()=>talk(true));
    await caller.waitForSelector('#mic.hearing');
    await ask('reply me');
    await caller.waitForTimeout(1200);
    assert.equal(await caller.innerText('#speech'),'','a reply started over the caller');
    await caller.evaluate(()=>talk(false));
    await caller.waitForSelector('#speech:not(:empty)',{timeout:2500});
    console.log('Reply waited until the caller finished speaking');

    await ask('end');
    await other.waitForSelector('#lobby');
    assert.match(await other.innerText('#error'),/ലിങ്ക്/);
    console.log('Ended room stops reconnecting');
  } finally { await browser.close(); }
  process.exit(0);
})().catch(e=>{console.error(e);process.exit(1);});
