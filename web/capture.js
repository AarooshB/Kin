// Sample the mic and the known speaker signal on the same clock. Only the
// microphone is sent to the call. The second input stays on this device.
class Capture extends AudioWorkletProcessor {
  constructor(options) {
    super();
    this.frame = new Int16Array(960);
    if (options.numberOfInputs === 2) this.reference = new Int16Array(960);
    this.index = this.phase = this.at = 0;
    // Averaging a few samples folds hiss and sibilants back into the speech
    // band. Filter at 7 kHz first, then take a sample 16000 times a second.
    const size = this.size = Math.max(1, Math.round(sampleRate / 16000 * 20)) | 1;
    const cutoff = Math.min(0.5, 7000 / sampleRate), middle = (size - 1) / 2;
    const taps = Array.from({length:size}, (_,i) => {
      const x = i - middle;
      const sinc = x ? Math.sin(2 * Math.PI * cutoff * x) / (Math.PI * x) : 2 * cutoff;
      return sinc * (0.54 + 0.46 * Math.cos(Math.PI * x / (middle + 1)));
    });
    const sum = taps.reduce((a,b) => a + b, 0);
    this.taps = Float32Array.from(taps, x => x / sum * 32768);
    // Each ring is written twice so that a window never wraps around.
    this.rings = [new Float32Array(size * 2), new Float32Array(size * 2)];
  }
  sample(ring) {
    let total = 0;
    for (let i=0; i<this.size; i++) total += this.taps[i] * ring[this.at + i];
    return Math.min(32767, Math.max(-32768, total));
  }
  process(inputs) {
    const audio = inputs[0]?.[0];
    const output = inputs[1]?.[0];
    if (!audio) return true;
    for (let i=0; i<audio.length; ++i) {
      const [mic,speaker] = this.rings;
      mic[this.at] = mic[this.at + this.size] = audio[i];
      if (this.reference) speaker[this.at] = speaker[this.at + this.size] = output ? output[i] : 0;
      this.at = (this.at + 1) % this.size;
      this.phase += 16000;
      if (this.phase >= sampleRate) {
        this.phase -= sampleRate;
        this.frame[this.index] = this.sample(mic);
        if (this.reference) this.reference[this.index] = this.sample(speaker);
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
    }
    return true;
  }
}
registerProcessor('capture', Capture);
