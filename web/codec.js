// IMA ADPCM, a quarter of the data of raw PCM. engine/codec.py mirrors this.
// Each packet stands alone: int16 predictor, step index, odd-length flag, codes.
const STEPS = Int32Array.of(
  7,8,9,10,11,12,13,14,16,17,19,21,23,25,28,31,34,37,41,45,50,55,60,66,73,80,88,97,107,118,130,143,157,173,190,
  209,230,253,279,307,337,371,408,449,494,544,598,658,724,796,876,963,1060,1166,1282,1411,1552,1707,1878,2066,
  2272,2499,2749,3024,3327,3660,4026,4428,4871,5358,5894,6484,7132,7845,8630,9493,10442,11487,12635,13899,15289,
  16818,18500,20350,22385,24623,27086,29794,32767);
const SHIFTS = [-1,-1,-1,-1,2,4,6,8];

function advance(state, code) {
  const step = STEPS[state.index];
  let change = step >> 3;
  if (code & 1) change += step >> 2;
  if (code & 2) change += step >> 1;
  if (code & 4) change += step;
  state.value = Math.min(32767, Math.max(-32768, state.value + (code & 8 ? -change : change)));
  state.index = Math.min(88, Math.max(0, state.index + SHIFTS[code & 7]));
}

export class Encoder {
  constructor() { this.state = {value:0, index:0}; }
  encode(samples) {
    const state = this.state, packet = new Uint8Array(4 + (samples.length + 1 >> 1));
    new DataView(packet.buffer).setInt16(0, state.value, true);
    packet[2] = state.index;
    packet[3] = samples.length & 1;
    for (let i=0; i<samples.length; i++) {
      let gap = samples[i] - state.value, step = STEPS[state.index], code = 0;
      if (gap < 0) { code = 8; gap = -gap; }
      if (gap >= step) { code |= 4; gap -= step; }
      if (gap >= step >> 1) { code |= 2; gap -= step >> 1; }
      if (gap >= step >> 2) code |= 1;
      packet[4 + (i >> 1)] |= i & 1 ? code << 4 : code;
      advance(state, code);
    }
    return packet;
  }
}

export function decode(packet) {
  if (packet.length < 5 || packet[2] > 88) throw Error('audio');
  const state = {value:new DataView(packet.buffer, packet.byteOffset).getInt16(0, true), index:packet[2]};
  const samples = new Int16Array((packet.length - 4) * 2 - (packet[3] & 1));
  for (let i=0; i<samples.length; i++) {
    const byte = packet[4 + (i >> 1)];
    advance(state, i & 1 ? byte >> 4 : byte & 15);
    samples[i] = state.value;
  }
  return samples;
}
