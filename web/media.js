import {Encoder, decode} from './codec.js';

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
  if (!['me', 'guest'].includes(role) || !['hi','ml'].includes(lang) ||
      !/^[A-Za-z0-9_-]{43}$/.test(secret || '')) throw Error('invite');
  const bytes = atob(secret.replace(/-/g, '+').replace(/_/g, '/') + '=');
  return {role, lang, key: Uint8Array.from(bytes, c => c.charCodeAt(0))};
}

// A separate session for each speaker. Only the Mac and this link have the key.
// With `resilient`, a dropped connection is reopened on its own and the last few
// seconds of speech are sent once it is back.
export class Channel {
  constructor(url, event, onEnd, resilient = false) {
    this.url = new URL(url);
    this.event = event;
    this.onEnd = onEnd;
    this.outgoing = this.incoming = Promise.resolve();
    this.rtt = this.failures = this.occupied = 0;
    this.link = 'good';
    if (resilient) {
      this.device = Array.from(crypto.getRandomValues(new Uint8Array(8)), x => x.toString(16).padStart(2,'0')).join('');
      this.encoder = new Encoder();
      this.held = [];
      this.pulse = setInterval(() => this.check(), 1000);
    }
  }
  async open() {
    const {role, lang, key} = invite(this.url);
    this.language = role === 'me' ? 'en' : lang;
    this.otherLanguage = role === 'me' ? lang : 'en';
    this.key = await crypto.subtle.importKey('raw', key, 'AES-GCM', false, ['encrypt', 'decrypt']);
    if (this.closed) return;
    this.endpoint = new URL('/stream/' + role, this.url);
    this.endpoint.protocol = this.endpoint.protocol === 'https:' ? 'wss:' : 'ws:';
    this.connect();
  }
  connect() {
    clearTimeout(this.retry);
    this.retry = null;
    this.challenge = this.caption = null;
    this.joined = false;
    this.heard = performance.now();
    const ws = this.ws = new WebSocket(this.endpoint);
    ws.binaryType = 'arraybuffer';
    ws.onclose = e => { if (ws === this.ws) this.dropped(e.code); };
    ws.onmessage = ({data}) => {
      if (ws !== this.ws) return;
      this.heard = performance.now();
      this.incoming = this.incoming.then(() => this.receive(data,ws)).catch(() => this.fail(ws));
    };
  }
  dropped(code) {
    if (this.closed) return;
    // Another device may be a connection of ours that the Mac has yet to notice.
    this.occupied = code === 4001 ? this.occupied + 1 : 0;
    const lasting = [4000,4003].includes(code) || this.occupied > 4;
    // Initial transport errors can be transient too. The join screen sets
    // its own shorter deadline, and invalid/expired invitations never retry.
    if (!this.device || lasting) return this.end(code);
    this.joined = false;
    this.lostAt ||= performance.now();
    if (performance.now() - this.lostAt > 120000) return this.end(1006);
    this.ws = null;
    this.challenge = null;
    this.setLink('lost');
    const delay = code === 4001 ? 2000 : Math.min(4000, 250 * 2 ** this.failures++);
    clearTimeout(this.retry);
    this.retry = setTimeout(() => this.connect(), delay);
  }
  // Reopen now, for example when the phone wakes up or changes network.
  wake() {
    if (this.closed || !this.endpoint) return;
    if (!this.ws) this.connect();
    else if (performance.now() - this.heard > 3000) this.abandon();
  }
  abandon() {
    const ws = this.ws;
    this.ws = null;
    ws?.close(4002); // A retry, distinct from a deliberate hang-up.
    this.dropped(1006);
  }
  check() {
    if (this.closed || !this.ws) return;
    const silent = performance.now() - this.heard;
    if (silent > 7000) return this.abandon();
    if (!this.joined) return;
    if ((this.beat = !this.beat)) this.send('p', encoder.encode(String(Math.round(performance.now()) % 1e9)));
    this.setLink(silent > 3500 || this.rtt > 900 ? 'weak' : 'good');
    const pace = this.link === 'weak' ? 2 : this.rtt > 400 ? 1 : 0;
    if (pace !== this.pace) this.send('q' + (this.pace = pace));
  }
  setLink(link) {
    if (link === this.link) return;
    this.link = link;
    this.event({type:'link', link});
  }
  async receive(data, ws) {
    if (this.closed || ws !== this.ws) return;
    if (!this.challenge) {
      this.challenge = data;
      this.send(this.device ? 'join:' + this.device : 'join');
      return;
    }
    const packet = new Uint8Array(await crypto.subtle.decrypt({
      name:'AES-GCM', iv:data.slice(0,12), additionalData:join(encoder.encode('out'), this.challenge)
    }, this.key, data.slice(12)));
    if (this.closed || ws !== this.ws) return;
    const type = String.fromCharCode(packet[0]);
    const bytes = packet.slice(1);
    if (type === 'p') {
      const trip = Math.round(performance.now()) % 1e9 - Number(decoder.decode(bytes));
      if (trip >= 0) this.rtt = this.rtt ? this.rtt * 0.6 + trip * 0.4 : trip;
    }
    if (type === 'j') {
      const message = JSON.parse(decoder.decode(bytes));
      if (message.type === 'joined' && message.language !== this.language) return this.end(4003);
      if (message.type === 'left' || message.type === 'listening') this.caption = null;
      if (message.type === 'subtitle' && (this.language !== 'en' ||
          message.language !== 'en' || message.source !== this.otherLanguage)) return;
      if (message.type === 'translation') {
        // A caption and its next audio frame form one listener-only message.
        this.caption = message.language === this.language && message.source === this.otherLanguage
          ? message : null;
        return;
      }
      if (message.type === 'joined') {
        this.joined = this.member = true;
        this.failures = this.occupied = this.lostAt = this.rtt = this.pace = 0;
        this.setLink('good');
      }
      this.event(message);
      if (message.type === 'joined' && this.held) {
        const recent = Date.now() - 6000;
        for (const frame of this.held.splice(0)) {
          if (message.resumed && frame.at >= recent) this.send('a',frame.data);
        }
      }
    }
    if ((type === 's' || type === 'S') && this.caption) {
      const samples = type === 'S' ? decode(bytes) : new Int16Array(bytes.buffer);
      this.event({type:'sound', samples, text:this.caption.text, turn:this.caption.turn});
      this.caption = null;
    }
    if (type === 'R' && this.language === 'en') this.event({type:'original',samples:decode(bytes)});
    if (type === 'r' && this.language === 'en' && bytes.length && bytes.length % 2 === 0)
      this.event({type:'original',samples:new Int16Array(bytes.buffer)});
    if (type === 'v') this.event({type:'video', bytes});
  }
  send(type, data = new Uint8Array()) {
    if (this.closed) return;
    if (type === 'm' && this.held) this.held.length = 0;
    if (type === 'a' && this.device && this.member && !this.joined) {
      // Keep up to six seconds of speech from the gap.
      this.held.push({data,at:Date.now()});
      if (this.held.length > 100) this.held.shift();
      return;
    }
    const ws = this.ws, challenge = this.challenge;
    if (!challenge || !ws || (!this.joined && !type.startsWith('join'))) return;
    if (type === 'v' && ws.bufferedAmount > 16000) return;
    if (ws.bufferedAmount > 250000) return this.fail();
    if (type === 'a' && this.device) {
      type = 'A';
      data = this.encoder.encode(new Int16Array(data));
    }
    this.outgoing = this.outgoing.then(async () => {
      if (this.closed || ws !== this.ws || ws.readyState !== WebSocket.OPEN) return;
      const iv = crypto.getRandomValues(new Uint8Array(12));
      const payload = await crypto.subtle.encrypt({
        name:'AES-GCM', iv, additionalData:join(encoder.encode('in'), challenge)
      }, this.key, join(encoder.encode(type), data));
      if (!this.closed && ws === this.ws && ws.readyState === WebSocket.OPEN) ws.send(join(iv, payload));
    }).catch(() => this.fail(ws));
  }
  fail(ws = this.ws) {
    if (this.closed || this.ws !== ws) return;
    if (this.device && this.member) this.abandon();
    else this.end(1006);
  }
  end(code) {
    if (this.closed) return;
    this.close();
    this.onEnd(code);
  }
  close() {
    this.closed = true;
    if (this.held) this.held.length = 0;
    clearInterval(this.pulse);
    clearTimeout(this.retry);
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
    this.heard = this.talking = false;
    this.floor = 60;
  }
  feed(samples) {
    let sum = 0;
    for (const x of samples) sum += x * x;
    const rms = Math.sqrt(sum / samples.length);
    this.level = Math.min(1,rms / 1500);
    this.score = rms > 85 ? Math.min(this.score + 1,4) : Math.max(this.score - 1,0);
    if (this.score >= 4) this.heard = true;
    // Follow the room's background level, so that a fan is not taken for speech.
    this.floor = rms < this.floor ? rms : Math.min(1500, this.floor * 1.006 + 0.3);
    this.talking = rms > Math.max(200, this.floor * 3);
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
