// Drops real connections during a call. The runner simulates the translator.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const readline = require('node:readline').createInterface({input:process.stdin});
const [,,me,family] = process.argv;
const replies = readline[Symbol.asyncIterator]();
const ask = async command => { console.log('>' + command); return (await replies.next()).value; };
(async()=>{
  const browser = await chromium.launch({args:['--use-fake-ui-for-media-stream','--use-fake-device-for-media-stream']});
  try {
    const pages = [];
    for (const link of [me,family]) {
      const page = await (await browser.newContext({viewport:{width:390,height:844}})).newPage();
      page.setDefaultTimeout(9000);
      await page.addInitScript(()=>{
        const audio = new AudioContext(), out = audio.createMediaStreamDestination();
        MediaDevices.prototype.getUserMedia = async () => { await audio.resume(); return new MediaStream(out.stream.getAudioTracks().map(t=>t.clone())); };
        const noise = audio.createBuffer(1,audio.sampleRate*2,audio.sampleRate);
        noise.getChannelData(0).forEach((_,i,a)=>{a[i]=Math.random()*0.5-0.25;});
        window.talk = on => {
          window.source?.stop(); window.source=null;
          if (on) { const s=window.source=audio.createBufferSource(); s.buffer=noise; s.loop=true; s.connect(out); s.start(); }
        };
      });
      await page.goto(link);
      await page.click('#voice');
      await page.waitForSelector('#stage');
      pages.push(page);
    }
    const [grandchild,grandma] = pages;
    const connected = page => page.waitForFunction(()=>document.querySelector('#stage').dataset.link==='good' &&
      document.querySelector('#waiting') && document.querySelector('#status').textContent.match(/Connected|കണക്റ്റായി/));
    await Promise.all(pages.map(connected));

    await ask('drop family');
    await grandma.waitForSelector('#stage[data-link=lost]');
    assert.equal(await grandma.isVisible('#lobby'),false,'sent back to the start');
    await Promise.all(pages.map(connected));
    console.log('Dropped caller returned without touching anything');

    await ask('drop family');
    await ask('reply family');
    await grandma.waitForSelector('#speech:not(:empty)');
    console.log('Reply sent during the gap was played after it');
    await grandma.waitForSelector('#interrupt',{state:'hidden'});

    await ask('drop me');
    await Promise.all(pages.map(connected));

    await grandchild.evaluate(()=>talk(true));
    await grandchild.waitForSelector('#mic.hearing');
    await ask('reply me');
    await grandchild.waitForTimeout(1200);
    assert.equal(await grandchild.innerText('#speech'),'','a reply started over the caller');
    await grandchild.evaluate(()=>talk(false));
    await grandchild.waitForSelector('#speech:not(:empty)',{timeout:2500});
    console.log('Reply waited until the caller finished speaking');

    await ask('end');
    await grandma.waitForSelector('#lobby');
    assert.match(await grandma.innerText('#error'),/ലിങ്ക്/);
    console.log('Ended room stops reconnecting');
  } finally { await browser.close(); }
  process.exit(0);
})().catch(e=>{console.error(e);process.exit(1);});
