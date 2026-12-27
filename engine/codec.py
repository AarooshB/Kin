"""IMA ADPCM. A quarter of the data of raw PCM on a weak phone connection.

Each packet stands alone: little-endian int16 predictor, step index, a flag
for an odd sample count, then two 4-bit samples per byte. web/codec.js mirrors it."""
import struct

import numba
import numpy as np

STEPS = np.array([
    7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60, 66, 73, 80, 88, 97,
    107, 118, 130, 143, 157, 173, 190, 209, 230, 253, 279, 307, 337, 371, 408, 449, 494, 544, 598, 658, 724, 796,
    876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066, 2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871,
    5358, 5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899, 15289, 16818, 18500, 20350, 22385, 24623,
    27086, 29794, 32767], np.int32)
SHIFTS = np.array([-1, -1, -1, -1, 2, 4, 6, 8], np.int32)


@numba.njit(cache=True)
def advance(code, value, index):
    step = STEPS[index]
    change = step >> 3
    if code & 1:
        change += step >> 2
    if code & 2:
        change += step >> 1
    if code & 4:
        change += step
    value += -change if code & 8 else change
    return min(32767, max(-32768, value)), min(88, max(0, index + SHIFTS[code & 7]))


@numba.njit(cache=True)
def encode_samples(samples, value, index):
    codes = np.zeros(len(samples), np.uint8)
    for i in range(len(samples)):
        gap = int(samples[i]) - value
        code = 8 if gap < 0 else 0
        gap, step = abs(gap), STEPS[index]
        if gap >= step:
            code |= 4
            gap -= step
        if gap >= step >> 1:
            code |= 2
            gap -= step >> 1
        if gap >= step >> 2:
            code |= 1
        codes[i] = code
        value, index = advance(code, value, index)
    return codes, value, index


@numba.njit(cache=True)
def decode_samples(codes, value, index):
    samples = np.zeros(len(codes), np.int16)
    for i in range(len(codes)):
        value, index = advance(int(codes[i]), value, index)
        samples[i] = value
    return samples


class Encoder:
    def __init__(self):
        self.value = self.index = 0

    def encode(self, pcm):
        samples = np.frombuffer(pcm, "<i2")
        head = struct.pack("<hBB", self.value, self.index, len(samples) & 1)
        codes, value, index = encode_samples(samples, self.value, self.index)
        self.value, self.index = int(value), int(index)
        if len(codes) & 1:
            codes = np.append(codes, np.uint8(0))
        return head + (codes[::2] | codes[1::2] << 4).tobytes()


def decode(packet):
    if len(packet) < 5:
        raise ValueError("Short audio packet")
    value, index, odd = struct.unpack("<hBB", packet[:4])
    if index > 88 or odd > 1:
        raise ValueError("Invalid audio packet")
    packed = np.frombuffer(packet, np.uint8, offset=4)
    codes = np.empty(len(packed) * 2, np.uint8)
    codes[::2], codes[1::2] = packed & 15, packed >> 4
    return decode_samples(codes[:len(codes) - odd], value, index).astype("<i2").tobytes()


decode(Encoder().encode(bytes(6)))  # Compile before the first call.
