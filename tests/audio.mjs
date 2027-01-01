import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {EchoFilter} from '../web/media.js';
import {PhoneVoice} from '../web/voice.js';

// Independent, reproducible signals with most energy in the speech band.
function signal(seed) {
  let low=0;
  return Int16Array.from({length:960*26},()=>{
    seed=(1664525*seed+1013904223)>>>0;
    low=low*0.69 + (seed/2**32 - 0.5)*9000;
    return low;
  });
}

const local=signal(13), speaker=signal(101);
function mix(delay, level, voiceGain) {
  const echo=new EchoFilter();
  const result=new Int16Array(local.length);
  for (let start=0; start<result.length; start+=960) {
    const block=result.subarray(start,start+960);
    for (let i=start; i<start+960; i++) {
      const t=i-delay, k=Math.floor(t);
      const output=(speaker[k]||0)*(1-(t-k))+(speaker[k+1]||0)*(t-k);
      result[i]=Math.round(local[i]*voiceGain + level*output);
    }
    echo.filter(block,speaker.subarray(start,start+960));
  }
  return result;
}
function rms(data) {
  return Math.sqrt(data.reduce((sum,x)=>sum+x*x,0)/data.length);
}

test('independent mic audio passes unchanged while the speaker is playing',()=>{
  assert.deepEqual(mix(0,0,1),local);
});
test('output never enters a silent mic',()=>{
  assert.equal(rms(mix(2200,0,0)),0);
});
test('echo cancellation tracks speaker delay and phase',()=>{
  for (const delay of [0,640,1259.33,2197.67,4800]) {
    const clean=mix(delay,0.55,0);
    assert.ok(rms(clean.subarray(5760)) < 25,'residual echo at delay '+delay);
  }
});
test('speech overlapping a louder echo still comes through',()=>{
  const clean=mix(1259.33,0.9,0.45);
  const error=Float32Array.from(clean,(x,i)=>x-local[i]*0.45);
  assert.ok(rms(error) < rms(local)*0.14, 'near-end speech was lost');
});

test('two similar pitched voices keep their own syllables',()=>{
  // Both voices have a similar pitch, but different inflection and harmonics.
  // A short correlation window alone can falsely match individual vowels.
  function voice(base,rate,harmonic) {
    let phase=0;
    return Int16Array.from({length:960*26},(_,i)=>{
      const time=i/16000;
      phase+=2*Math.PI*(base+10*Math.sin(time*rate))/16000;
      return 4700*(Math.sin(phase)+0.55*Math.sin(phase*2)+0.3*Math.sin(phase*harmonic));
    });
  }
  const near=voice(165,8,5), far=voice(169,5,7);
  const cleaned=near.slice(), echo=new EchoFilter();
  for(let i=0; i<near.length; i+=960) {
    echo.filter(cleaned.subarray(i,i+960),far.subarray(i,i+960));
  }
  const error=Float32Array.from(cleaned,(x,i)=>x-near[i]);
  assert.ok(rms(error) < rms(near)*0.03, 'suppressed an independent vowel');
});

test('compressed speech matches the Mac decoder and stays clear',async()=>{
  const {Encoder,decode}=await import('../web/codec.js');
  const {execFileSync}=await import('node:child_process');
  const encoder=new Encoder(), frames=[];
  let packet;
  for(let i=0; i<5; i++) {
    packet=encoder.encode(local.subarray(i*960,(i+1)*960));
    frames.push(decode(packet));
  }
  assert.equal(packet.length,484);
  const error=Float32Array.from(frames[4],(x,i)=>x-local[4*960+i]);
  assert.ok(rms(error)<rms(local)*0.2);
  const python=execFileSync('.venv/bin/python',['-c',
    'import sys;from engine.codec import decode;sys.stdout.buffer.write(decode(sys.stdin.buffer.read()))'],{input:packet});
  assert.deepEqual(new Int16Array(python.buffer.slice(python.byteOffset,python.byteOffset+python.length)),frames[4]);
});

// Feed the real worklet in render quanta, on a synthetic audio clock.
const loadCapture = new Function('sampleRate','registerProcessor','AudioWorkletProcessor',
  readFileSync('web/capture.js','utf8'));
function capture(rate, input, reference=false) {
  const samples = [];
  let Capture;
  loadCapture(rate, (_,type) => { Capture = type; }, class {
    port = {postMessage: packet => {
      const frame = new Int16Array(reference ? packet[0] : packet);
      assert.equal(frame.length,960);
      if (reference) assert.deepEqual(new Int16Array(packet[1]),frame);
      samples.push(...frame);
    }};
  });
  const node = new Capture({numberOfInputs:reference ? 2 : 1});
  for (let n=0; n<input.length; n+=128) {
    const block = input.subarray(n,n+128);
    node.process(reference ? [[block],[block]] : [[block]]);
  }
  return samples;
}

function tone(rate,hz) {
  return Float32Array.from({length:rate*3},(_,i) => 0.5*Math.sin(2*Math.PI*hz*i/rate));
}

test('microphone capture keeps speech and removes what would alias',()=>{
  for (const rate of [44100,48000]) {
    const level = hz => rms(capture(rate,tone(rate,hz)).slice(960))/(16384/Math.SQRT2);
    for (const hz of [200,1000,4000]) assert.ok(Math.abs(level(hz)-1)<0.05,'lost '+hz);
    for (const hz of [10000,13000]) assert.ok(level(hz)<0.02,'aliased '+hz);
  }
});

test('capture preserves timing and pitch between non-integer sample rates',()=>{
  for (const rate of [8000,11025,16000,22050,24000,44100,48000]) {
    const hz = rate<16000 ? 2900 : rate===24000 ? 5700 : 4000;
    const samples = capture(rate,tone(rate,hz));
    assert.equal(samples.length,48000,'three seconds at '+rate);
    // Ignore startup, then measure the energy outside the original tone.
    const steady = samples.slice(960);
    let sine=0, cosine=0, energy=0;
    for (let i=0; i<steady.length; ++i) {
      const angle = 2*Math.PI*hz*i/16000;
      sine += steady[i]*Math.sin(angle);
      cosine += steady[i]*Math.cos(angle);
      energy += steady[i]**2;
    }
    const signal = 2*(sine*sine+cosine*cosine)/steady.length;
    assert.ok(energy-signal < signal*1e-4,'distorted '+hz+' Hz at '+rate);
  }
});

test('echo reference stays aligned through silent gaps and filter tails',()=>{
  const input = tone(44100,1900);
  input.fill(0,1234,45000);
  input.fill(0,97000);
  input[108671] = 1;
  assert.equal(capture(44100,input,true).length,48000);
});

test('a phone interruption while talking does not strand a waiting reply',async t=>{
  let talking = true;
  const played = [];
  // Use the playback queue with a ready output instead of a physical speaker.
  const voice = Object.assign(Object.create(PhoneVoice.prototype,{running:{value:true}}),{
    queue:[], generation:0, update(){}, talking:() => talking,
    bus:{clear(){}, play(samples){ played.push(samples); }},
  });
  t.after(() => voice.clear());
  voice.receive({samples:speaker,turn:1,text:'hello'});
  assert.equal(played.length,0);
  voice.pause();
  await voice.resume();
  assert.equal(played.length,0,'interrupted the listener');
  voice.pause();
  talking = false;
  await voice.resume();
  await voice.resume();
  assert.deepEqual(played,[speaker]);
  assert.equal(voice.queue.length,0);
});
