// One continuous media output for the whole call. The meter checks that
// speech samples reach it before reporting playback to the Mac.
export class PhoneVoice {
  constructor(bus, update, show, volume = 2.2, talking = () => false) {
    this.talking = talking;
    this.bus = bus;
    this.update = update;
    this.show = show;
    this.queue = [];
    this.generation = 0;
    this.blocked = false;
    const ctx = bus.context;
    // Give quiet syllables more level and round off peaks before they clip.
    // The shaper's input range is [-1,1], so reserve room for up to 4x gain.
    this.volume = ctx.createGain();
    this.volume.gain.value = volume / 4;
    this.limiter = ctx.createWaveShaper();
    this.limiter.curve = Float32Array.from({length:8193}, (_,i) => {
      const x = (i-4096)/1024;
      if (Math.abs(x) <= 0.65) return x;
      return Math.sign(x)*(0.65 + 0.30*Math.tanh((Math.abs(x)-0.65)/0.30));
    });
    this.output = ctx.createAnalyser();
    this.volume.connect(this.limiter).connect(this.output);
    this.output.fftSize = 4096;
    this.levels = new Float32Array(this.output.fftSize);
    this.stream = ctx.createMediaStreamDestination();
    this.output.connect(this.stream);
    this.silence = ctx.createConstantSource();
    this.silence.offset.value = 0;
    this.silence.connect(this.stream);
    this.silence.start();
    this.player = document.getElementById('output');
    this.player.muted = false;
    this.player.srcObject = this.stream.stream;
    this.player.onpause = () => {
      if (!this.closed && this.player.paused && !this.starting) this.pause();
    };
  }
  setVolume(value) {
    this.volume.gain.setTargetAtTime(value / 4,this.bus.context.currentTime,0.015);
  }
  get running() {
    const track = this.stream.stream.getAudioTracks()[0];
    return !this.closed && this.bus.context.state === 'running' &&
      !this.player.muted && !this.player.paused && this.player.readyState >= 2 &&
      track?.readyState === 'live' && track.enabled && !track.muted;
  }
  async enable() {
    if (this.closed) return false;
    const ctx = this.bus.context;
    const generation = this.generation;
    if (!this.running) {
      try {
        const resume = ctx.state === 'running' ? undefined : ctx.resume();
        this.player.muted = false;
        const play = this.player.play();
        await Promise.race([Promise.all([resume,play]), new Promise(resolve => setTimeout(resolve,1600))]);
      } catch { /* Keep the phrase available for a user gesture. */ }
    }
    if (generation !== this.generation || this.closed) return false;
    this.blocked = !this.running;
    // A phone interruption can cancel the timer for a reply that was waiting
    // for the listener to finish speaking. It has no active source to restart.
    if (!this.blocked && !this.active) this.next();
    this.update();
    return !this.blocked;
  }
  stopSource() {
    this.generation++;
    clearInterval(this.watch);
    clearTimeout(this.waiting);
    this.bus.clear();
    this.starting = this.speaking = false;
  }
  pause() {
    if (this.closed) return;
    this.stopSource();
    this.blocked = true;
    this.update();
  }
  clear() {
    this.stopSource();
    this.queue = [];
    this.active = this.last = null;
    this.update();
  }
  close() {
    this.closed = true;
    this.clear();
    this.volume.disconnect();
    this.limiter.disconnect();
    this.output.disconnect(this.stream);
    this.silence.stop();
    this.silence.disconnect();
    this.player.onpause = null;
    this.player.pause();
    this.player.srcObject = null;
    this.stream.stream.getTracks().forEach(track => track.stop());
  }
  receive(reply) {
    reply.arrived = performance.now();
    if (this.queue.length >= 24) this.queue.shift();
    this.queue.push(reply);
    this.next();
  }
  // Let the listener finish their sentence before the other voice starts.
  next() {
    clearTimeout(this.waiting);
    if (this.closed || this.active || !this.queue.length) return;
    if (this.talking() && performance.now() - this.queue[0].arrived < 5000)
      this.waiting = setTimeout(() => this.next(), 80);
    else this.start(this.queue.shift());
  }
  // Brief local connection cue. Use the same volume and echo reference as
  // speech, without making this a reply, a replay target or a delivery receipt.
  signal() {
    if (!this.running || this.blocked || this.closed) return false;
    if (!this.active && !this.queue.length && !this.talking()) {
      const cue = Int16Array.from({length:2646}, (_,i) => {
        const t = i / 22050;
        return 1900 * Math.sin(Math.PI * i / 2646) ** 2 * Math.sin(2 * Math.PI * (420 + 1200*t) * t);
      });
      this.bus.play(cue,null,this.volume);
    }
    return true;
  }
  live(samples) {
    // Live audio shares the same volume, echo reference and unlocked player.
    // Never queue stale mic audio while the browser has suspended playback.
    if (this.closed || this.blocked) return;
    if (!this.running) return this.pause();
    this.bus.play(samples,null,this.volume,true);
  }
  audible() {
    this.output.getFloatTimeDomainData(this.levels);
    return this.running && this.levels.some(x => Math.abs(x) > 0.003);
  }
  async start(reply) {
    if (this.closed) return;
    this.stopSource();
    const generation = this.generation;
    this.active = reply;
    this.starting = true;
    this.blocked = false;
    if (!reply.preview && !reply.whole && !reply.kept) this.keep(reply);
    try {
      if (!this.running) await this.enable();
      if (generation !== this.generation) return;
      if (!this.running) return this.pause();
      this.starting = false;
      this.blocked = false;
      const done = () => {
        if (generation !== this.generation) return;
        clearInterval(this.watch);
        if (!this.speaking) return this.pause();
        this.active = null;
        this.speaking = false;
        this.next();
        this.update();
      };
      this.bus.play(reply.samples, done, this.volume);
      const started = performance.now();
      const duration = reply.samples.length / 22.05;
      this.watch = setInterval(() => {
        if (generation !== this.generation) return;
        // Check actual samples at the speaker connection. Some browsers report
        // 'running' even when the audio clock is frozen after a route change.
        if (!this.speaking) {
          if (this.audible()) {
            this.speaking = true;
            if (!reply.preview) this.show(reply);
            this.update();
          }
        }
        if (performance.now() - started > (this.speaking ? duration + 1800 : 1800))
          this.pause();
      },40);
      this.update();
    } catch {
      if (generation === this.generation) this.pause();
    }
  }
  resume() {
    if (this.active && this.blocked) return this.start(this.active);
    return this.enable();
  }
  skip() {
    this.stopSource();
    this.active = null;
    this.blocked = false;
    this.next();
    this.update();
  }
  // A turn arrives in several pieces. Replay all of it, not the last piece.
  keep(reply) {
    reply.kept = true;
    const last = this.last;
    if (last && last.turn !== null && last.turn === reply.turn) {
      const samples = new Int16Array(last.samples.length + reply.samples.length);
      samples.set(last.samples);
      samples.set(reply.samples,last.samples.length);
      this.last = {turn:reply.turn, whole:true, samples, text:last.text + ' ' + reply.text};
    } else this.last = {turn:reply.turn, whole:true, samples:reply.samples, text:reply.text};
  }
  endTurn() {
    if (this.last) this.last.turn = null;
  }
  replay() {
    if (this.last) this.start({...this.last});
  }
}
