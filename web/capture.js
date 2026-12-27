// Sample the mic and the known speaker signal on the same clock. Only the
// microphone is sent to the call. The second input stays on this device.
class Capture extends AudioWorkletProcessor {
  constructor(options) {
    super();
    this.frame = new Int16Array(960);
    if (options.numberOfInputs === 2) this.reference = new Int16Array(960);
    this.index = this.total = this.speaker = this.count = this.phase = 0;
  }
  process(inputs) {
    const audio = inputs[0]?.[0];
    const output = inputs[1]?.[0];
    if (!audio) return true;
    for (let i=0; i<audio.length; ++i) {
      this.total += audio[i];
      if (output) this.speaker += output[i];
      this.count++;
      this.phase += 16000;
      if (this.phase >= sampleRate) {
        this.phase -= sampleRate;
        const scale = 32768 / this.count;
        this.frame[this.index] = Math.min(32767, Math.max(-32768, this.total * scale));
        if (this.reference) this.reference[this.index] = Math.min(32767, Math.max(-32768, this.speaker * scale));
        this.index++;
        this.total = this.speaker = this.count = 0;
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
