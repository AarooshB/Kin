const encoder = new TextEncoder();
const decoder = new TextDecoder();
function join(...arrays) {
  const result = new Uint8Array(arrays.reduce((size, a) => size + a.byteLength, 0));
  let pos = 0;
  for (const array of arrays) {
    result.set(new Uint8Array(array), pos);
    pos += array.byteLength;
  }
  return result;
}

export function invite(url) {
  const [role, lang, secret] = new URL(url).hash.slice(1).split('.');
  if (!['me', 'family'].includes(role) || !['hi','ml'].includes(lang) ||
      !/^[A-Za-z0-9_-]{43}$/.test(secret || '')) throw Error('invite');
  const bytes = atob(secret.replace(/-/g, '+').replace(/_/g, '/') + '=');
  return {role, lang, key: Uint8Array.from(bytes, c => c.charCodeAt(0))};
}

// A separate session for each speaker. Only the Mac and this link have the key.
export class Channel {
  constructor(url, event, onEnd) {
    this.url = new URL(url);
    this.event = event;
    this.onEnd = onEnd;
    this.outgoing = this.incoming = Promise.resolve();
  }
  async open() {
    const {role, lang, key} = invite(this.url);
    this.language = role === 'me' ? 'en' : lang;
    this.otherLanguage = role === 'me' ? lang : 'en';
    this.key = await crypto.subtle.importKey('raw', key, 'AES-GCM', false, ['encrypt', 'decrypt']);
    if (this.closed) return;
    const endpoint = new URL('/stream/' + role, this.url);
    endpoint.protocol = endpoint.protocol === 'https:' ? 'wss:' : 'ws:';
    const ws = this.ws = new WebSocket(endpoint);
    ws.binaryType = 'arraybuffer';
    ws.onclose = e => { if (!this.closed) this.onEnd(e.code); };
    ws.onmessage = ({data}) => {
      this.incoming = this.incoming.then(() => this.receive(data)).catch(() => this.fail());
    };
  }
  async receive(data) {
    if (this.closed) return;
    if (!this.challenge) {
      this.challenge = data;
      this.send('join');
      return;
    }
    const packet = new Uint8Array(await crypto.subtle.decrypt({
      name:'AES-GCM', iv:data.slice(0,12), additionalData:join(encoder.encode('out'), this.challenge)
    }, this.key, data.slice(12)));
    if (this.closed) return;
    const type = String.fromCharCode(packet[0]);
    const bytes = packet.slice(1);
    if (type === 'j') {
      const message = JSON.parse(decoder.decode(bytes));
      if (message.type === 'joined' && message.language !== this.language) return this.fail();
      if (message.type === 'left' || message.type === 'listening') this.caption = null;
      if (message.type === 'subtitle' && (this.language !== 'en' ||
          message.language !== 'en' || message.source !== this.otherLanguage)) return;
      if (message.type === 'translation') {
        // A caption and its next audio frame form one listener-only message.
        this.caption = message.language === this.language && message.source === this.otherLanguage
          ? message.text : null;
        return;
      }
      this.event(message);
    }
    if (type === 's' && this.caption) {
      this.event({type:'sound', samples:new Int16Array(bytes.buffer), text:this.caption});
      this.caption = null;
    }
    if (type === 'r' && this.language === 'en' && bytes.length && bytes.length % 2 === 0)
      this.event({type:'original',samples:new Int16Array(bytes.buffer)});
    if (type === 'v') this.event({type:'video', bytes});
  }
  send(type, data = new Uint8Array()) {
    if (!this.challenge || this.closed) return;
    if (type === 'v' && this.ws.bufferedAmount > 48000) return;
    if (this.ws.bufferedAmount > 250000) return this.fail();
    this.outgoing = this.outgoing.then(async () => {
      if (this.closed || this.ws.readyState !== WebSocket.OPEN) return;
      const iv = crypto.getRandomValues(new Uint8Array(12));
      const payload = await crypto.subtle.encrypt({
        name:'AES-GCM', iv, additionalData:join(encoder.encode('in'), this.challenge)
      }, this.key, join(encoder.encode(type), data));
      if (!this.closed && this.ws.readyState === WebSocket.OPEN) this.ws.send(join(iv, payload));
    }).catch(() => this.fail());
  }
  fail() {
    if (!this.closed) this.onEnd(1006);
    this.close();
  }
  close() {
    this.closed = true;
    this.ws?.close();
  }
}

export class AudioBus {
  constructor() {
    this.context = new AudioContext({latencyHint:'interactive'});
    this.playing = new Set();
    this.until = 0;
  }
  releaseCapture() {
    this.node?.disconnect();
    this.src?.disconnect();
    if (this.reference) this.reference.disconnect(this.node);
    this.reference = null;
    if (this.node) {
      this.node.port.onmessage = null;
      this.node.port.close();
    }
    this.node = this.src = null;
  }
  async capture(stream, send, reference = null) {
    const ctx = this.context;
    this.releaseCapture();
    this.module ||= ctx.audioWorklet.addModule('/capture.js');
    await this.module;
    const src = ctx.createMediaStreamSource(stream);
    const node = new AudioWorkletNode(ctx, 'capture', {
      channelCount:1, channelCountMode:'explicit', numberOfInputs:reference ? 2 : 1
    });
    const echo = reference && new EchoFilter();
    if (reference) {
      this.reference = reference;
      reference.connect(node,0,1);
    }
    node.port.onmessage = ({data}) => {
      if (!Array.isArray(data)) return send(data);
      const [mic,speaker] = data;
      echo.filter(new Int16Array(mic),new Int16Array(speaker));
      send(mic);
    };
    // No microphone audio leaves this graph. The worklet produces only zeros.
    src.connect(node).connect(ctx.destination);
    this.node = node;
    this.src = src;
  }
  play(samples, ended, target = this.context.destination, live = false) {
    const ctx = this.context;
    if (ctx.state === 'closed') return;
    if (ctx.state !== 'running') ctx.resume().catch(() => {});
    const buf = ctx.createBuffer(1, samples.length, live ? 16000 : 22050);
    const floats = buf.getChannelData(0);
    for (let i=0; i<samples.length; ++i) floats[i] = samples[i] / 32768;
    const source = ctx.createBufferSource();
    source.buffer = buf;
    source.connect(target);
    const now = ctx.currentTime;
    // Leave room for network jitter between live 60 ms frames. Catch up
    // after a network stall instead of accumulating delay for the whole call.
    if (live && this.until > now + 0.6) this.clear();
    const start = live && this.until <= now ? now + 0.12 : Math.max(now,this.until);
    this.until = start + buf.duration;
    this.playing.add(source);
    source.onended = () => {
      if (this.playing.delete(source)) ended?.();
    };
    source.start(start);
  }
  clear() {
    for (const sound of this.playing) sound.stop();
    this.playing.clear();
    this.until = 0;
  }
  close() {
    this.clear();
    this.releaseCapture();
    if (this.context.state !== 'closed') this.context.close();
  }
}

export const microphone = {audio:{echoCancellation:true, noiseSuppression:true, autoGainControl:true, channelCount:1}};
export const stopStream = stream => stream?.getTracks().forEach(t => t.stop());

// Detect sustained input, ignoring single clicks and quiet background hiss.
// Only level and timing are retained. Each worklet frame is 60 ms long.
export class MicCheck {
  constructor() {
    this.reset();
  }
  reset() {
    this.started = performance.now();
    this.level = this.score = 0;
    this.heard = false;
  }
  feed(samples) {
    let sum = 0;
    for (const x of samples) sum += x * x;
    const rms = Math.sqrt(sum / samples.length);
    this.level = Math.min(1,rms / 1500);
    this.score = rms > 85 ? Math.min(this.score + 1,4) : Math.max(this.score - 1,0);
    if (this.score >= 4) this.heard = true;
  }
  get status() {
    if (this.heard) return 'detected';
    return performance.now() - this.started < 8000 ? 'checking' : 'quiet';
  }
}

// Browser echo cancellation handles the room. This second pass removes
// delayed copies of Kin's own synthesized voice that still reach the mic.
// Work runs outside the audio thread. No decision depends on who spoke first.
export class EchoFilter {
  constructor() {
    this.history = new Int16Array(16 * 400 + 960);
    this.delay = 0;
    this.remaining = 0;
  }
  filter(mic, speaker) {
    const h = this.history;
    const end = h.length - speaker.length;
    h.copyWithin(0,speaker.length);
    h.set(speaker,end);
    if (speaker.some(x=>Math.abs(x)>30)) this.remaining = h.length;
    if (this.remaining <= 0) {
      this.path=this.candidate=null;
      return;
    }
    this.remaining -= mic.length;

    // Find the best normalized correlation over up to 400 ms of output delay.
    // The coarse pass uses every fourth sample, followed by a full-rate fit.
    let power = 0;
    for (let i=0; i<mic.length; i+=4) power += mic[i]*mic[i];
    if (power < mic.length/4 * 20**2) return;
    let best = 0, match = 0;
    for (let pos=0; pos<=end; pos+=4) {
      let dot=0, energy=0;
      for (let i=0; i<mic.length; i+=4) {
        const x = h[pos+i];
        dot += mic[i]*x;
        energy += x*x;
      }
      if (energy < 10000) continue;
      const score = dot*dot / (energy*power);
      if (score > best) { best = score; match = pos; }
    }
    // Fit a single delay and gain across the whole 60 ms block. Short windows
    // can mistake the pitch of a local vowel for an echo and erase the vowel.
    let input=0;
    for (const x of mic) input+=x*x;
    let fit = null;
    if (best >= 0.08) {
      for (const center of [end-this.delay,match]) {
        for (let pos=Math.max(0,center-5); pos<=Math.min(end-1,center+5); pos++) {
          const candidate=this.fit(mic,input,pos);
          if (candidate && (!fit || candidate.score>fit.score)) fit=candidate;
        }
      }
    }
    // Only learn from a strong match that also follows changes in the waveform.
    // Two different people can sound alike without sharing these details.
    const previous=this.candidate;
    this.candidate=fit && fit.score>0.32 && this.matchesDetail(mic,fit) ? fit : null;
    const stable=this.candidate && previous && Math.abs(fit.pos-previous.pos)<=3 &&
      (fit.a+fit.b)*(previous.a+previous.b)>0;
    if (this.candidate && (fit.score>0.92 || stable)) {
      this.path=fit;
      this.delay=end-fit.pos;
      this.age=0;
    } else if (!this.path || ++this.age>12) return;

    // During double-talk use the last trusted path. If it is no longer reducing
    // the mic energy, leave the mic alone until we can measure the path again.
    const {pos,a,b}=this.path;
    let error=0;
    for (let i=0; i<mic.length; i++) {
      const clean=mic[i]-a*h[pos+i]-b*h[pos+i+1];
      error+=clean*clean;
    }
    if (error>=input) return;
    const residual=Math.max(0.03,Math.min(1,error/input*16));
    for (let i=0; i<mic.length; i++) {
      const clean=mic[i]-a*h[pos+i]-b*h[pos+i+1];
      mic[i]=Math.max(-32768,Math.min(32767,Math.round(clean*residual)));
    }
  }
  fit(mic,input,pos) {
    // Fit two adjacent samples because speaker delays are usually fractional.
    const h=this.history;
    let xx=0, yy=0, xy=0, mx=0, my=0;
    for (let i=0; i<mic.length; i++) {
      const x=h[pos+i], y=h[pos+i+1];
      xx+=x*x; yy+=y*y; xy+=x*y; mx+=mic[i]*x; my+=mic[i]*y;
    }
    const determinant=xx*yy-xy*xy;
    if (xx<mic.length*30**2 || determinant<=1e-5*xx*yy) return;
    const a=(mx*yy-my*xy)/determinant, b=(my*xx-mx*xy)/determinant;
    if (Math.abs(a)+Math.abs(b)>2) return;
    return {pos,a,b,score:(a*mx+b*my)/input};
  }
  matchesDetail(mic,{pos,a,b}) {
    const h=this.history;
    let prev=a*h[pos]+b*h[pos+1], dot=0, xx=0, yy=0;
    for (let i=1; i<mic.length; i++) {
      const sample=a*h[pos+i]+b*h[pos+i+1];
      const x=sample-prev, y=mic[i]-mic[i-1];
      dot+=x*y; xx+=x*x; yy+=y*y;
      prev=sample;
    }
    return dot > 0.42*Math.sqrt(xx*yy);
  }
}
