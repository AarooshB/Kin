# Audio call measurements

These are local tests on one Apple silicon Mac. The comparison starts from `e5df1a6`. All test rooms used loopback and synthetic media. No public tunnel, physical phone or Bluetooth headset was involved.

## Opening an invitation

The guest page now preloads the three JavaScript modules needed by the call screen. The comparison alternated between the same page with and without the preload tags. A Playwright route delayed every HTTP request by 120 ms. Each run used a fresh browser context. The microphone stub recorded the time of its first request and left permission pending.

| Median navigation to microphone request, seven runs each | Without preload | With preload |
| --- | ---: | ---: |
| Chromium | 521 ms | 270 ms |
| WebKit | 524 ms | 273 ms |

Each module was requested once per navigation in both versions. These figures exclude permission decisions, connection setup and translation.

## Microphone and speaker

The capture test fed 128-sample blocks through the browser worklet. Three seconds of 8 kHz input produced 24,000 samples before the fix and 48,000 afterwards, the expected duration at 16 kHz.

For a half-scale 4 kHz sine at 44.1 kHz, the ratio of energy in the original tone to the remaining energy went from 15.6 to 68.3 dB at capture. After encoding and decoding the same 60 ms packets with Kin's audio codec it went from 14.5 to 21.6 dB. The 48 kHz comparison stayed at 18.6 dB after the codec. The calculation projects the output onto sine and cosine at the original frequency after skipping the first 960 samples. This measures distortion of a test signal. Speech intelligibility still needs listening tests on real devices.

Run `npm run test:audio` for sample timing, pitch, echo, playback recovery and transport checks.

## Mac dashboard

For an already published local room with no participants, 100 consecutive status requests had a median duration of 7.447 ms before and 0.183 ms afterwards. A representative response body shrank from 15,134 to 221 bytes. The dashboard now identifies the session whose invitations it has already fetched, so the server skips QR generation on those polls. QR sizes vary by link.

## Translation timing

The real-time room benchmark used the same generated audio files for both versions. It excludes network and device playback delays. For one pass over seven synthetic turns, including two simultaneous speakers, all translated text matched.

| Median time | Before | After |
| --- | ---: | ---: |
| First translated sound after speech starts | 2.493 s | 2.490 s |
| Last audio packet ready after speech ends | 399 ms | 483 ms |
| Estimated end of playback after speech ends | 3.546 s | 3.350 s |

The short English example varied most. One trace showed an extra translation pass after a pause. Repeating that example five times per version gave median final packet delays of 269 and 271 ms. This small sample does not establish a change in translation speed.

To repeat, use the same `--audio` directory for both versions and separate output files.

```sh
.venv/bin/python -m tests.bench_live --only 'short|both|noisy' --repeat 1 --audio .runtime/bench-audio --out .runtime/calls.json
.venv/bin/python -m tests.bench_live --only '^en-short$' --repeat 5 --audio .runtime/bench-audio --out .runtime/repeat.json
```
