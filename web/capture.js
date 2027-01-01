// Sample the mic and the known speaker signal on the same clock. Only the
// microphone is sent to the call. The second input stays on this device.
class Capture extends AudioWorkletProcessor {
  constructor(options) {
    super();
    this.frame = new Int16Array(960);
    if (options.numberOfInputs === 2) this.reference = new Int16Array(960);
    this.index = this.phase = this.at = this.tail = 0;
    // Low-pass at 7 kHz (or below the input Nyquist on a narrow-band route).
    // At 44.1 kHz the 16 kHz output instants fall at 160 different offsets
    // between input samples. Rounding them to whole samples adds audible tones.
    const size = this.size = Math.max(21, Math.round(sampleRate / 16000 * 20)) | 1;
    const cutoff = 7000 / Math.max(sampleRate, 16000), middle = (size - 1) / 2;
    const phases = sampleRate % 16000 === 0 ? 1 : sampleRate % 8000 === 0 ? 2 : 160;
    this.taps = Array.from({length:phases}, (_,phase) => {
      const taps = new Float32Array(size);
      let sum = 0;
      for (let i=0; i<size; ++i) {
        const x = i - middle + phase / phases;
        const sinc = x ? Math.sin(2 * Math.PI * cutoff * x) / (Math.PI * x) : 2 * cutoff;
        taps[i] = sinc * (0.54 + 0.46 * Math.cos(Math.PI * x / (middle + 1)));
        sum += taps[i];
      }
      for (let i=0; i<size; ++i) taps[i] *= 32768 / sum;
      return taps;
    });
    // Each ring is written twice so that a window never wraps around.
    this.rings = [new Float32Array(size * 2), new Float32Array(size * 2)];
  }
  sample(ring, taps) {
    let total = 0;
    for (let i=0; i<this.size; i++) total += taps[i] * ring[this.at + i];
    return Math.min(32767, Math.max(-32768, total));
  }
  process(inputs) {
    const audio = inputs[0]?.[0];
    const output = inputs[1]?.[0];
    if (!audio) return true;
    const [mic,speaker] = this.rings;
    for (let i=0; i<audio.length; ++i) {
      mic[this.at] = mic[this.at + this.size] = audio[i];
      if (this.reference) {
        // Between replies the reference is silent. Stop filtering once the
        // last nonzero sample has passed through the whole window.
        const value = output ? output[i] : 0;
        if (value) this.tail = this.size;
        speaker[this.at] = speaker[this.at + this.size] = value;
      }
      this.at = (this.at + 1) % this.size;
      this.phase += 16000;
      while (this.phase >= sampleRate) {
        this.phase -= sampleRate;
        const taps = this.taps[Math.floor(this.phase * this.taps.length / 16000)];
        this.frame[this.index] = this.sample(mic,taps);
        if (this.tail) this.reference[this.index] = this.sample(speaker,taps);
        this.index++;
        if (this.index === this.frame.length) {
          const frames = [this.frame.buffer];
          if (this.reference) frames.push(this.reference.buffer);
          this.port.postMessage(this.reference ? frames : frames[0],frames);
          this.frame = new Int16Array(960);
          if (this.reference) this.reference = new Int16Array(960);
          this.index = 0;
        }
      }
      if (this.tail) this.tail--;
    }
    return true;
  }
}
registerProcessor('capture', Capture);
