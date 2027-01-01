// Run with a local-only server. No real microphone, camera or contact is used.
const {chromium, webkit} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const url = process.argv[2] || 'http://127.0.0.1:18638';
const online = process.argv.includes('--tunnel');
const folder = '.runtime';
const launch = async () => {
  const android = await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream']});
  const ios = await webkit.launch({executablePath:process.env.WEBKIT_PATH});
  const errors = [];
  const watch = p => {
    p.on('pageerror', e => { console.error(e.message); errors.push(e.message); });
    p.on('console', msg => { if (msg.type() === 'error') console.log(msg.text().split('http')[0]); });
    p.setDefaultTimeout(18000);
  };
  // Sound settings sit behind one button. Open it, act, and close it again.
  async function inSound(p, act) {
    if (!await p.isVisible('#sheet')) await p.click('#more');
    await act();
    if (await p.isVisible('#sheet')) await p.click('#sheetClose');
  }
  const replay = p => inSound(p, () => p.click('#replay'));
  const micDetected = p => inSound(p, () => p.waitForSelector('#micCheck[data-state=detected]'));
  async function hangUp(p) {
    await p.click('#hang');
    assert.equal(await p.isVisible('#stage'),true,'one tap ended the call');
    await p.click('#endYes');
  }
  async function joinDevice(browser, link, who, laptop=false) {
    const p = await browser.newPage(laptop ? {viewport:{width:1280,height:820}} :
      {viewport:who === 'me' ? {width:390,height:844} : {width:360,height:780}, isMobile:true, hasTouch:true});
    watch(p);
    await p.addInitScript(simulateSession => {
      // Exercise continuous playback on WebKit builds with and without AudioSession.
      if (simulateSession && !navigator.maxTouchPoints)
        Object.defineProperty(navigator,'maxTouchPoints',{value:5});
      if (simulateSession && !navigator.audioSession)
        Object.defineProperty(navigator,'audioSession',{value:{type:'auto'}});
      window.camEvents = [];
      window.addEventListener('click',ev => window.camEvents.push(ev.target.tagName + ' ' + ev.target.closest('button')?.id),true);
      const audio = new AudioContext();
      const dest = audio.createMediaStreamDestination();
      const canvas = document.createElement('canvas');
      canvas.width=320; canvas.height=320;
      const ctx = canvas.getContext('2d');
      let count=0;
      setInterval(()=>{ctx.fillStyle = '#4080af';ctx.fillRect(0,0,320,320);ctx.fillStyle = 'white';ctx.font='32px sans-serif';ctx.fillText('Test '+count++,30,160)},100);
      MediaDevices.prototype.getUserMedia = async options => {
        // Our WebKit fake, unlike a browser-provided microphone, can need
        // a user gesture before its independent audio context will run.
        await Promise.race([audio.resume(),new Promise(done=>setTimeout(done,200))]);
        const stream = new MediaStream();
        if (options.audio) {
          if (window.deny) throw new DOMException('Denied','NotAllowedError');
          window.captures = (window.captures || 0) + 1;
          window.micTrack = dest.stream.getAudioTracks()[0].clone();
          stream.addTrack(window.micTrack);
        }
        if (options.video) {
          window.camEvents.push('getVideo');
          stream.addTrack(canvas.captureStream(10).getVideoTracks()[0]);
        }
        return stream;
      };
      window.say = async samples => {
        await audio.resume();
        const values = Int16Array.from(samples);
        const b = audio.createBuffer(1, values.length, 16000);
        b.copyToChannel(Float32Array.from(values, a=>a/32768),0);
        const s = audio.createBufferSource();
        s.buffer = b;
        s.connect(dest);
        window.utteranceDone = new Promise(done=>{s.onended=()=>done(true);});
        s.start();
      };
      // Observe the last node connected to the real output. Keep that connection
      // intact and mirror the signal only to the test mic and recognizer.
      window.received = 0;
      window.rendered = [];
      window.overlap = [];
      window.replyEnergy = {};
      window.playedCaptions = [];
      document.addEventListener('DOMContentLoaded',()=>{
        const speech = document.getElementById('speech');
        if (!speech) return;
        new MutationObserver(()=>{
          if (speech.textContent) window.playedCaptions.push(speech.textContent);
        }).observe(speech,{childList:true});
      });
      window.sampleRate = audio.sampleRate;
      const connect = AudioNode.prototype.connect;
      AudioNode.prototype.connect = function(target, ...args) {
        const result = connect.call(this,target,...args);
        if (!(this instanceof AnalyserNode) || !(target instanceof MediaStreamAudioDestinationNode)) return result;
        window.output = this;
        const speaker = audio.createMediaStreamSource(target.stream);
        const player = document.getElementById('output');
        // WebKit can run Kin's output before it unlocks the independent
        // synthetic microphone. Check the actual player graph for the cue.
        if (location.hash.startsWith('#guest.')) {
          const values = new Float32Array(this.fftSize);
          const check = setInterval(()=>{
            if (this.context.state === 'closed') return clearInterval(check);
            this.getFloatTimeDomainData(values);
            if (!player.paused && values.some(x=>Math.abs(x)>0.01)) {
              window.cue = performance.now();
              clearInterval(check);
            }
          },20);
        }
        const echo = audio.createDelay();
        echo.delayTime.value = 0.04;
        const leak = window.leak = audio.createGain();
        leak.gain.value = 0.25;
        speaker.connect(echo).connect(leak).connect(dest);
        const probe = audio.createScriptProcessor(2048,1,1);
        speaker.connect(probe).connect(dest);
        let quiet = Infinity;
        probe.onaudioprocess = ({inputBuffer}) => {
          if (window.output !== this || player.srcObject !== target.stream || player.paused ||
            player.muted || player.readyState < 2 || player.volume <= 0) return;
          if (this.context.state !== 'running') { quiet = Infinity; return; }
          const data = inputBuffer.getChannelData(0);
          const audible = data.some(x => Math.abs(x) > 0.015);
          if (!document.getElementById('lobby').hidden) {
            if (audible) window.testAudible = true;
            return;
          }
          if (audible) window.lastSound = performance.now();
          if (audible && quiet > 0.65) {
            window.received++;
            window.during = {mic:window.micTrack.readyState,session:navigator.audioSession?.type};
          }
          if (audible) {
            const stats = window.replyEnergy[window.received] ||= {power:0,peak:0,n:0};
            for (const sample of data) {
              stats.n++;
              stats.power+=sample*sample;
              stats.peak=Math.max(stats.peak,Math.abs(sample));
            }
          }
          quiet = audible ? 0 : quiet + inputBuffer.duration;
          if ([1,3].includes(window.received) && quiet < 0.35) {
            const capture = window.received === 1 ? window.rendered : window.overlap;
            capture.push(...Int16Array.from(data,x => Math.max(-32768, Math.min(32767, x*32768))));
          }
          if (window.originalSamples && quiet < 0.35)
            window.originalSamples.push(...Int16Array.from(data,x=>Math.max(-32768,Math.min(32767,x*32768))));
        };
        return result;
      };
      document.addEventListener('click',()=>audio.resume(),true);
    },who === 'ml' && !laptop);
    await p.goto(link);
    if (who !== 'me') {
      await p.waitForSelector('#stage');
      assert.equal(await p.isVisible('#lobby'),false);
      assert.equal(await p.evaluate(()=>window.captures),1);
      assert.equal(await p.evaluate(()=>window.camEvents.includes('getVideo')),false);
      assert.equal(await p.getAttribute('#cc','aria-pressed'),'false');
      assert.equal(await p.locator('.stageBottom .controls button:visible').count(),3);
      await p.waitForFunction(()=>!document.querySelector('#restore').hidden ||
        (window.output.context.state==='running' && !document.querySelector('#output').paused));
      if (await p.isVisible('#restore')) await p.click('#restore');
      await p.waitForSelector('#restore',{state:'hidden'});
      // Let the connection cue reach the speaker. It must not count as a
      // translation, make an echo reply, or populate the replay control.
      await p.waitForFunction(()=>performance.now()-window.cue>950);
      assert.ok(await p.evaluate(()=>window.received<=1));
      assert.deepEqual(await p.evaluate(()=>window.playedCaptions),[]);
      await p.evaluate(()=>{window.received=0; window.rendered=[]; window.replyEnergy={};});
      return p;
    }
    if (!online) await p.screenshot({caret:'initial',path:folder+'/'+who+'.png'});
    if (!online) {
      if (laptop) {
        await p.evaluate(()=>{window.deny=true;});
        await p.click('#testMic');
        await p.waitForFunction(()=>document.querySelector('#micResult').textContent.includes('Allow microphone'));
        await p.evaluate(()=>{window.deny=false;});
        await p.click('#testMic');
        await p.waitForFunction(()=>document.querySelector('#micResult').textContent.includes('No sound'));
        assert.equal(await p.evaluate(()=>window.micTrack.readyState),'ended');
        console.log('Denied and silent microphone checks passed');
      }
      await p.click('#testMic');
      await p.waitForFunction(()=>window.micTrack?.readyState === 'live');
      const sample = fs.readFileSync(folder+'/en.pcm');
      await p.evaluate(raw => window.say(raw),Array.from(new Int16Array(sample.buffer,sample.byteOffset,sample.byteLength/2)));
      await p.waitForSelector('#micResult.passed');
      await p.evaluate(()=>window.utteranceDone);
      assert.equal(await p.evaluate(()=>window.micTrack.readyState),'ended');
      await p.evaluate(()=>{window.captures=0;});
      console.log('Mic test picked up input and closed the mic',who);
    }
    await p.click('#testVoice');
    await p.waitForFunction(()=>window.testAudible);
    await p.click('#join');
    await p.waitForSelector('#stage');
    assert.equal(await p.getAttribute('#cc','aria-pressed'),'false','captions must start off');
    assert.equal(await p.isVisible('#captions'),false);
    return p;
  }
  try {
    const admin = await android.newPage({viewport:{width:1280,height:820}});
    watch(admin);
    await admin.goto(url);
    assert.equal(await admin.evaluate(async()=> (await (await fetch('/control',{method:'POST',headers:{'X-Call':'local','Content-Type':'application/json'},body:'{"action":"state"}'})).json()).local),!online);
    assert.equal(await admin.isVisible('#stop'), false);
    await admin.waitForSelector('#form');
    await admin.locator('[value=ml]').check();
    await admin.screenshot({caret:'initial',path:folder+'/desktop.png'});
    for(const lang of (online ? ['ml'] : ['ml','hi'])){
      const otherTab = await android.newPage();
      await otherTab.goto(url);
      await otherTab.waitForSelector('#create');
      await admin.locator('[value='+lang+']').check();
      await admin.click('#create');
      await admin.waitForSelector('#own');
      const firstAddress = await admin.getAttribute('#own','href');
      if (await otherTab.isVisible('#create')) await otherTab.click('#create');
      await otherTab.waitForSelector('#own');
      assert.ok(await otherTab.getAttribute('#own','href') === firstAddress,
        'another setup tab replaced the existing call');
      await otherTab.close();
      await admin.waitForSelector('#qr',{timeout:online ? 1840000 : 18000});
      const links = await admin.evaluate(async()=>await (await fetch('/control',{method:'POST',headers:{'X-Call':'local','Content-Type':'application/json'},body:'{"action":"state","links":true}'})).json());
      assert.equal(links.language, lang);
      if (!online) await admin.screenshot({caret:'initial',path:folder+'/scan.png'});
      assert.equal(await admin.getAttribute('#own','href'),links.own);
      assert.equal(new URL(links.own).origin,new URL(url).origin);
      await admin.evaluate(()=>{
        Object.defineProperty(navigator,'clipboard',{
          configurable:true,
          value:{writeText:async link=>{window.invitation=link;}}
        });
      });
      for (const [button,role] of [['#copy','guest'],['#copyEnglish','me']]) {
        await admin.click(button);
        assert.ok(await admin.evaluate(link=>window.invitation===link,links[role]),
          'Incorrect invitation for '+role);
      }
      assert.ok(links.me !== links.guest);
      if (online) {
        assert.equal(new URL(links.guest).protocol,'https:');
        assert.equal(new URL(links.me).origin,new URL(links.guest).origin);
      }
      const me = await joinDevice(android,links.own,'me',lang === 'ml');
      assert.equal(await me.evaluate(()=>document.documentElement.lang),'en');
      await me.waitForSelector('#share');
      // Simulate the OS taking the host microphone during WhatsApp sharing.
      await me.evaluate(()=>{window.micTrack.stop(); document.dispatchEvent(new Event('visibilitychange'));});
      await me.waitForFunction(()=>window.captures===2);
      const them = await joinDevice(ios,links.guest,lang);
      assert.equal(await them.evaluate(()=>document.documentElement.lang),lang);
      await me.waitForFunction(()=>document.querySelector('#status').textContent==='Connected');
      await them.waitForFunction(()=>document.getElementById('remote').naturalWidth>0);
      assert.equal(await me.isVisible('#remote'),false,'guest video started without being chosen');
      await inSound(them, () => them.tap('#cam'));
      await me.waitForFunction(()=>document.getElementById('remote').naturalWidth>0);
      console.log('Both video streams connected',lang);
      await them.tap('#mic');
      await me.waitForFunction(()=>document.querySelector('#status').textContent==='Other mic off');
      await them.tap('#mic');
      await inSound(them, () => them.tap('#cam'));
      await me.waitForSelector('#remote',{state:'hidden'});
      await inSound(them, () => them.tap('#cam'));
      await me.waitForSelector('#remote').catch(async e=>{
        console.log(await them.evaluate(()=>{const v=document.querySelector('#self');return [window.camEvents, document.body.innerText,v.readyState,v.hidden,v.srcObject?.active,v.paused,v.videoWidth]}));
        throw e;
      });
      function speak(p, code){
        const raw = fs.readFileSync(folder+'/'+code+'.pcm');
        return p.evaluate(samples => window.say(samples),Array.from(new Int16Array(raw.buffer,raw.byteOffset,raw.byteLength/2)));
      }
      const englishReply = lang==='ml' ? /fine|well|okay|good/i : /how are you/i;
      const guestReply = lang==='ml' ? /നാളെ/ : /कल/;
      const count = p => p.evaluate(()=>window.received);
      const waitUntilQuiet = p => p.waitForFunction(()=>document.getElementById('interrupt').hidden);
      const received = (p,n) => p.waitForFunction(n=>window.received===n,n);
      // Without captions nothing covers the picture, and the voice still plays.
      await speak(me,'en');
      await received(them,1);
      assert.equal(await them.isVisible('#captions'),false,'a caption appeared without being asked for');
      if (!online) await them.screenshot({caret:'initial',path:folder+'/'+lang+'-plain.png'});
      await waitUntilQuiet(them);
      await them.waitForTimeout(900);
      await Promise.all([me,them].map(p=>p.evaluate(()=>{window.received=0; window.rendered=[]; window.replyEnergy={};})));
      await me.click('#cc');
      await inSound(them, () => them.click('#cc'));
      console.log('Testing English on Chromium to',lang,'on WebKit');
      await speak(me,'en');
      await received(them,1);
      await them.waitForSelector('#speech:not(:empty)');
      assert.match(await them.innerText('#speech'), guestReply);
      const strip = await them.locator('#captions').boundingBox();
      assert.ok(strip.height < 90,'the caption covers the picture');
      if (lang === 'ml') {
        assert.deepEqual(await them.evaluate(()=>window.during),{mic:'live',session:'play-and-record'});
        console.log('Desktop English to mobile Malayalam, microphone remained live');
      }
      assert.equal(await me.innerText('#speech'),'');
      assert.doesNotMatch(await me.innerText('#hint'),/call you|tomorrow/i);
      assert.equal(await count(me),0);
      await micDetected(me);
      await waitUntilQuiet(them);
      await them.waitForTimeout(1200);
      assert.equal(await count(me),0,'the guest speaker echoed into their microphone');
      if (lang === 'ml') {
        assert.equal(await them.evaluate(()=>window.captures),1);
      }
      await speak(them,lang);
      await received(me,1);
      await me.waitForSelector('#speech:not(:empty)');
      assert.match(await me.innerText('#speech'), englishReply);
      assert.doesNotMatch(await them.innerText('#hint'),/സുഖ|कैसे/);
      // A quick reply can arrive before the previous caption expires.
      assert.equal(await them.evaluate(()=>window.playedCaptions.length),1);
      await them.waitForSelector('#speech:empty',{state:'attached',timeout:4000});
      assert.equal(await them.innerText('#speech'),'');
      assert.equal(await them.isVisible('#captions'),false);
      await micDetected(them);
      await waitUntilQuiet(me);
      await me.waitForTimeout(1200);
      await admin.waitForFunction(()=>['meCheck','guestCheck'].every(id=>{
        const msg=document.getElementById(id).textContent;
        return msg.includes('Speech received') && msg.includes('Voice reached output');
      }));
      console.log('Host received both microphone and playback checks');
      assert.equal(await count(them),1,'the English speaker echoed into the microphone');
      assert.equal(await count(me),1);
      for (const [page, target] of [[me,'en'],[them,lang]]) {
        const {rate, samples} = await page.evaluate(() => {
          if (window.output.context.state !== 'running') throw Error('Silent output');
          return {rate:window.sampleRate,samples:window.rendered};
        });
        // The runner transcribes the synthetic replies to verify their content.
        const name = process.env.KIN_TEST_AUDIO + '/' + lang + '-' + target;
        fs.writeFileSync(name + '.pcm',Buffer.from(Int16Array.from(samples).buffer));
        fs.writeFileSync(name + '.rate',String(rate));
      }
      console.log(lang, 'One-way captions, voice, and echo rejection passed for each direction');
      // Both people start talking *over* their own translated playback.
      // The previous half-duplex client dropped these microphone frames.
      await Promise.all([me,them].map(replay));
      await Promise.all([me,them].map(p=>received(p,2)));
      await Promise.all([me,them].map(p=>p.waitForSelector('#interrupt')));
      const suffix = lang === 'ml' ? '-overlap' : '';
      // Still over the playback, but late enough that the reply is heard after it
      // with a silence between. Replies are counted by the silences.
      await them.waitForTimeout(700);
      await Promise.all([speak(me,'en'+suffix), speak(them,lang+suffix)]);
      for (const page of [me,them]) {
        assert.equal(await page.evaluate(()=>window.micTrack.enabled && window.micTrack.readyState === 'live'),true);
      }
      await Promise.all([me,them].map(p=>received(p,3)));
      await Promise.all([me,them].map(p=>p.waitForFunction(()=>{
        const labels=window.playedCaptions;
        return labels.length>=3;
      })));
      for (const page of [me,them]) console.log('Captions played',await page.evaluate(()=>window.playedCaptions));
      const incoming = await me.innerText('#speech'), outgoing = await them.innerText('#speech');
      console.log(lang, 'Both callers spoke over live playback', incoming,'/',outgoing);
      assert.match(incoming,lang === 'ml' ? /tomorrow/i : englishReply);
      assert.match(outgoing,lang === 'ml' ? /രാവിലെ|ഭക്ഷണം/ : guestReply);
      if (!online) await them.screenshot({caret:'initial',path:folder+'/'+lang+'-active.png'});
      await waitUntilQuiet(them);
      await waitUntilQuiet(me);
      await them.waitForTimeout(900);
      if (lang === 'ml') for (const [p, target] of [[me,'en'],[them,'ml']]) {
        const samples = await p.evaluate(()=>window.overlap);
        const file = process.env.KIN_TEST_AUDIO + '/overlap-' + target + '.pcm';
        fs.writeFileSync(file,Buffer.from(Int16Array.from(samples).buffer));
      }
      // Compare the exact same reply with and without the default boost.
      for (const page of [me,them]) {
        await page.locator('#volume').evaluate(el=>{
          el.value='1'; el.dispatchEvent(new Event('input'));
        });
      }
      await Promise.all([me,them].map(replay));
      await Promise.all([me,them].map(p=>received(p,4)));
      assert.equal(await them.evaluate(()=>window.captures),1);
      assert.equal(await me.evaluate(()=>window.captures),2);
      await Promise.all([me,them].map(waitUntilQuiet));
      for (const page of [me,them]) {
        const stats=await page.evaluate(()=>window.replyEnergy);
        const db=10*Math.log10((stats[3].power/stats[3].n)/(stats[4].power/stats[4].n));
        console.log('Default voice boost',db.toFixed(1),'dB. Peak',stats[3].peak.toFixed(3));
        assert.ok(db > 2 && db < 8 && stats[3].peak < 1);
      }
      console.log('Speaker output, mic recovery and replay passed',lang);
      await them.waitForTimeout(900);
      // In live mode the speaker's actual audio should start before their
      // utterance ends. Captions must arrive independently of English TTS.
      assert.equal(await them.isVisible('#liveChoice'),false);
      await inSound(me, async () => {
        await me.check('#liveVoice');
        await them.waitForSelector('#liveNotice');
        assert.equal(await me.isVisible('#replay'),false);
      });
      assert.equal(await count(me),4);
      await me.evaluate(()=>{window.originalSamples=[]});
      await speak(them,lang);
      await received(me,5);
      assert.equal(await me.innerText('#speech'),'');
      assert.equal(await them.evaluate(()=>Promise.race([window.utteranceDone,Promise.resolve(false)])),false);
      await me.locator('#speech').filter({hasText:englishReply}).waitFor().catch(async e=>{
        console.log('Captions so far',await me.evaluate(()=>window.playedCaptions),await them.innerText('#hint'));
        throw e;
      });
      if (!online) await me.screenshot({caret:'initial',path:folder+'/'+lang+'-subtitles.png'});
      await me.waitForTimeout(1200);
      assert.equal(await count(me),5,'unexpected additional speech after the original voice');
      const live = await me.evaluate(()=>({rate:window.sampleRate,samples:window.originalSamples}));
      const filename = process.env.KIN_TEST_AUDIO + '/live-' + lang;
      fs.writeFileSync(filename+'.pcm',Buffer.from(Int16Array.from(live.samples).buffer));
      fs.writeFileSync(filename+'.rate',String(live.rate));
      // The other direction must still deliver spoken translations.
      await them.waitForSelector('#speech:empty',{state:'attached'});
      await speak(me,'en');
      await them.locator('#speech').filter({hasText:guestReply}).waitFor();
      await them.waitForSelector('#interrupt');
      await waitUntilQuiet(them);
      assert.equal(await me.evaluate(()=>window.captures),2);
      await me.waitForTimeout(500);
      assert.equal(await count(me),5,'translated speech echoed back on the live mic');
      await inSound(me, () => me.uncheck('#liveVoice'));
      await them.waitForSelector('#liveNotice',{state:'hidden'});
      assert.equal(await me.innerText('#speech'),'');
      await speak(them,lang);
      await me.waitForSelector('#interrupt');
      await me.locator('#speech').filter({hasText:englishReply}).waitFor();
      await waitUntilQuiet(me);
      console.log(lang, 'Original audio, English subtitles, translated return speech and live switching passed');
      await replay(them);
      await received(them,6);
      // A browser interruption must preserve the interrupted phrase for a tap.
      await them.evaluate(()=>window.output.context.suspend());
      await them.waitForSelector('#restore');
      await them.waitForTimeout(950);
      const beforeRestore = await them.evaluate(()=>performance.now());
      await them.click('#restore');
      await them.waitForFunction(t=>window.lastSound > t && window.output.context.state==='running',beforeRestore);
      console.log('Interrupted audio resumed',lang);
      if (await them.isVisible('#interrupt')) await them.tap('#interrupt');
      await waitUntilQuiet(them);
      await them.waitForTimeout(900);
      await hangUp(me);
      await them.waitForSelector('#waiting');
      await hangUp(them);
      assert.equal(await them.evaluate(()=>window.micTrack.readyState),'ended');
      await them.click('#aboutTitle');
      await them.click('#testVoice');
      await them.waitForFunction(()=>window.testAudible);
      await them.click('#testMic');
      await them.waitForFunction(()=>window.micTrack.readyState==='live');
      await speak(them,lang);
      await them.waitForSelector('#micResult.passed');
      assert.equal(await them.evaluate(()=>window.micTrack.readyState),'ended');
      await admin.click('#stop');
      await admin.waitForSelector('#form');
      await me.close();await them.close();
    }
    await admin.locator('[value=ml]').check();
    await admin.click('#desktop');
    await admin.waitForSelector('#bridge');
    // Mock only the OS/WhatsApp devices. Keep the real worklets, model and output graph.
    await admin.evaluate(() => {
      const ctx = new AudioContext();
      const mic = ctx.createMediaStreamDestination(), tab = ctx.createMediaStreamDestination();
      const canvas = document.createElement('canvas');
      const track = canvas.captureStream().getVideoTracks()[0];
      track.getSettings = ()=>({displaySurface:'browser'});
      tab.stream.addTrack(track);
      MediaDevices.prototype.getDisplayMedia = async () => tab.stream;
      MediaDevices.prototype.getUserMedia = async () => mic.stream;
      MediaDevices.prototype.enumerateDevices = async () => [{deviceId:'loop',kind:'audiooutput',label:'BlackHole 2ch'}];
      AudioContext.prototype.setSinkId = async function(id){ this.routedTo = id; };
      const start = AudioBufferSourceNode.prototype.start;
      window.sinks = [];
      AudioBufferSourceNode.prototype.start = function(...args){
        if (this.buffer?.sampleRate === 22050) window.sinks.push(this.context.routedTo || 'speakers');
        return start.apply(this,args);
      };
      window.testBridge = async (samples, fromMic) => {
        await ctx.resume();
        const b = ctx.createBuffer(1, samples.length, 16000);
        b.copyToChannel(Float32Array.from(samples,a=>a/32768),0);
        const source = ctx.createBufferSource();
        source.buffer=b;
        source.connect(fromMic ? mic : tab);
        source.start();
      };
    });
    await admin.click('#connect');
    await admin.waitForSelector('#live');
    for (const code of ['en','ml']) {
      const raw = fs.readFileSync(folder+'/'+code+'.pcm');
      await admin.evaluate(([samples,fromMic])=>window.testBridge(samples,fromMic),
        [Array.from(new Int16Array(raw.buffer,raw.byteOffset,raw.byteLength/2)),code==='en']);
      await admin.waitForFunction(n=>window.sinks.length===n, code==='en'?1:2);
    }
    assert.deepEqual(await admin.evaluate(()=>window.sinks),['loop','speakers']);
    assert.match(await admin.innerText('#theirs'), /fine|well|okay|good/i);
    assert.equal(await admin.innerText('#mine'),'Sent');
    console.log('Simulated WhatsApp Web routing passed');
    await admin.click('#stop');
    await admin.waitForSelector('#form');
    assert.deepEqual(errors,[]);
    console.log('WebKit + Chromium checks passed');
  } finally { await ios.close();await android.close(); }
};
launch().catch(e=>{console.error(e);process.exit(1)});
