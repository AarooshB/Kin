import assert from 'node:assert/strict';
import test from 'node:test';
import {EchoFilter} from '../web/media.js';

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
test('microphone capture keeps speech and removes what would alias',async()=>{
  const {readFileSync}=await import('node:fs');
  for(const rate of [44100,48000]) {
    let Capture;
    const load=new Function('sampleRate','registerProcessor','AudioWorkletProcessor',readFileSync('web/capture.js','utf8'));
    load(rate,(_,type)=>{Capture=type;},class {constructor(){this.port={postMessage:x=>this.out.push(...new Int16Array(x))};}});
    const level=hz=>{
      const node=new Capture({numberOfInputs:1});
      node.out=[];
      for(let n=0; n<rate; n+=128)
        node.process([[Float32Array.from({length:128},(_,i)=>0.5*Math.sin(2*Math.PI*hz*(n+i)/rate))]]);
      assert.ok(Math.abs(node.out.length-16000)<1000);
      return rms(node.out.slice(960))/(16384/Math.SQRT2);
    };
    for(const hz of [200,1000,4000]) assert.ok(Math.abs(level(hz)-1)<0.05,'lost '+hz);
    for(const hz of [10000,13000]) assert.ok(level(hz)<0.02,'aliased '+hz);
  }
});
