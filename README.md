# Kin · Live translated calls

A voice call in the browser with optional video. One person speaks English and the other speaks Malayalam or Hindi. Each hears the other in their own language, a moment behind, while the other person is still talking.

- **Open the invitation and talk.** The guest joins in Safari or Chrome as soon as microphone access is allowed. The camera stays off until they choose it.
- **Translation runs on your Mac.** There is no paid API, and no cloud service hears the call.
- **Starts before the sentence ends.** Finished thoughts are spoken while the person carries on.

Listen to a sample: [English and Malayalam](examples/Malayalam.wav) · [English and Hindi](examples/Hindi.wav) (synthetic voices)

**Contents:** [Architecture](#architecture) · [Set up](#set-up) · [Make a call](#make-a-call) · [What to expect](#what-to-expect) · [Privacy and security](#privacy-and-security) · [Performance](#performance) · [Development](#development) · [Credits](#model-credits)

## Architecture

Both callers connect to one Mac, which hosts the call page, passes the video across and does all the translation. Cloudflare carries the traffic but does not have the keys to the media.

```mermaid
flowchart TB
    A["<b>English speaker</b><br/>phone or laptop browser"]
    B["<b>Malayalam or Hindi speaker</b><br/>phone or laptop browser"]
    T["<b>Cloudflare Quick Tunnel</b><br/>carries encrypted media"]

    subgraph mac["Your Mac"]
        S["<b>Call server</b> · server.py<br/>call page and WebSockets"]
        C["<b>Kin.app and setup page</b><br/>only on this Mac"]
        R["<b>Room</b> · call.py<br/>decrypts and passes video across"]
        G["<b>Echo guard</b> · echo.py<br/>removes Kin's own voice"]
        W["<b>Recognise</b> · speech.py<br/>Whisper for English<br/>SraVaani for Malayalam and Hindi"]
        M["<b>Interpret</b> · meaning.py<br/>Gemma 4 with recent conversation"]
        P["<b>Speak</b> · speech.py<br/>Piper voices"]
    end

    A <--> T
    B <--> T
    T <--> S
    S <--> R
    S <--> C
    R -- "speech" --> G
    G --> W
    W --> M
    M --> P
    P -- "translated voice" --> R

    classDef model fill:#6d4aff,stroke:#4b2fd0,color:#ffffff
    class W,M,P model
```

The purple steps are the models, which all run on the Mac. The English speaker can also join on the Mac itself, which skips the tunnel.

### From speech to translation

Each direction works the same way and both can run at once.

```mermaid
sequenceDiagram
    participant S as Speaker's browser
    participant R as Room on the Mac
    participant M as Local models
    participant L as Listener's browser

    S->>R: Encrypted speech, sent continuously
    R->>R: Remove Kin's own voice, detect speech
    loop About every 0.3 s while they talk
        R->>M: Everything said in this turn so far
        M->>M: Recognise, then interpret in context
        M-->>R: Finished thoughts not yet spoken, as voice
        R-->>L: Encrypted voice and caption
    end
    S->>R: A short pause
    R->>M: The complete turn
    M-->>R: Whatever is left
    R-->>L: The last piece
```

Kin does not translate word by word, on purpose. In Malayalam and Hindi the word that means “not” comes at the end, so an early guess could say the opposite of what was meant. A thought is passed on once the next one has begun or a pause shows that it is complete.

The recogniser's transcript is often slightly wrong. The language model reads it together with the recent conversation and works out what was most likely meant, so “the broken plat” becomes “the broken plate” after a plate was mentioned. It is asked for casual, spoken Malayalam and Hindi, including the everyday English words people mix in.

### Where things are

| Path | What it does |
|---|---|
| `engine/server.py` | Setup page, call page, tunnel and invitation links |
| `engine/call.py` | The two-person room: encryption, turns, delivery and reconnection |
| `engine/echo.py` | Finds and removes Kin's own voice when one device hears the other |
| `engine/speech.py`, `listen.py` | Speech recognition and spoken replies |
| `engine/meaning.py`, `conversation.py` | Interpretation in context and checked everyday phrases |
| `web/` | Setup page and call page, with no framework or build step |
| `scripts/`, `Setup.command` | Installation and the Mac app |
| `tests/`, `benchmarks/` | Tests, timing tools and recorded results |

## Set up

You need:

- A Mac with Apple silicon and macOS 15 or later
- 32 GB of memory or more for live translation. Kin uses about 18 GB. Smaller Macs use simpler translation models that wait for each pause and make less use of the conversation.
- About 20 GB of free disk space
- Python 3.11 and Apple's command line tools (`xcode-select --install`)

```sh
git clone https://github.com/AarooshB/Kin.git
cd Kin
./Setup.command
```

Setup downloads the models, checks them against known hashes, builds **Kin.app** in this folder and opens it. Keep the app in the project folder. If a model fails its check, move that file out of `models/` and run setup again.

## Make a call

1. **Open Kin.app.** Give the languages a moment to load. If it is already running, choose **Kin → Open Kin** in the menu bar.
2. **Choose Malayalam or Hindi and click Create call links.** You can join on this Mac straight away. The QR code and invitation appear once the public page is reachable.
3. **Join as the English speaker.** Click **Join on this Mac** or scan the QR code with your phone. Select **Join voice call** or **Join video call** and check that the screen says **You · English**.
4. **Send the other person their invitation.** Tap **Share invite link**, or on the Mac click **Copy Malayalam invitation** (or Hindi). Do not send them your English link, because each link sets the speaker's language.
5. **They open the invitation and allow the microphone.** The page joins automatically in their language. A short sound marks the connection when playback is available. If the speaker button appears, tap it once. Avoid opening their link yourself because that takes their seat. If WhatsApp's built-in browser blocks the microphone, the page explains how to open Safari or Chrome.
6. **Talk normally.** Short sentences with small pauses are translated soonest. Headphones give the best result.
7. **Finish.** Hang up, then click **End session and disable links** on the Mac.

Keep the Mac awake, online and plugged in, with its lid open. WhatsApp only carries the link, so do not start a WhatsApp call at the same time: it could take over the microphone.

<details>
<summary><b>Instructions you can send with the link (മലയാളം, हिंदी)</b></summary>

**മലയാളം**  
ലിങ്ക് തുറക്കൂ. മൈക്ക് ഉപയോഗിക്കാൻ അനുമതി നൽകൂ. മലയാളത്തിൽ സംസാരിച്ചാൽ മതി. മറുപടിയും മലയാളത്തിൽ കേൾക്കാം.

**हिंदी**  
लिंक खोलें। माइक्रोफ़ोन इस्तेमाल करने की अनुमति दें। हिंदी में बोलें। जवाब भी हिंदी में सुनाई देगा।

</details>

<details>
<summary><b>Captions, original voice and other call controls</b></summary>

- The guest has three large controls for the microphone, sound and ending the call. Tap **ശബ്ദം** or **आवाज़** for volume, replay, camera and captions. Ending a call needs a second tap to confirm.
- **Captions** are off at the start of every call. Tap **Captions** to show the last line or two that you heard, and again to hide them.
- **Original voice**, under **Sound**, lets the English speaker hear the other person's real voice with English captions in place of the English voice. The other person sees a notice while it is on.
- **Skip** stops the translation that is playing. You can reply without pressing it.
- **Mic on** switches your microphone off. A red bar says so until you switch it back on.

</details>

<details>
<summary><b>If someone cannot be heard</b></summary>

- Before joining in English, click **Test microphone** and say a few words. On the guest screen after hanging up, open **ഈ കോളിനെക്കുറിച്ച്** or **इस कॉल के बारे में** for the local mic and speaker tests. This local test stops on sustained sound or after eight seconds. No test audio is saved or sent.
- Once both people join, Kin checks the two microphones automatically. Say a few words on each device. Each caller has a level meter under **Sound**. The Mac setup screen shows input, playback and weak connection warnings next to each name. The English caller can also see the network round trip to the Mac under **Sound**.
- **Mic picked up sound** means the browser detected sustained input. **Speech received** means that the Mac detected a spoken phrase. **Voice reached output** means the translated samples reached an active browser player. Only the listener can confirm that their speaker played the sound at a comfortable volume.
- If a mic is unavailable, use the restart control and allow microphone access. If you see **No sound detected yet**, try speaking close to that device and check which microphone the browser is using.

</details>

<details>
<summary><b>If there is no sound on an iPhone</b></summary>

- Open the separate Malayalam invitation in Safari. Allow the microphone. If Safari pauses playback, tap the large speaker button.
- During a call, tap **ശബ്ദം** (**Sound**). **വീണ്ടും കേൾക്കൂ** replays the last Malayalam reply, and the slider changes the voice volume on that device. You can also use the iPhone’s volume buttons while the voice is playing. Check the audio output if a Bluetooth device is connected. If sound is interrupted, tap **ശബ്ദത്തിനായി ഇവിടെ തൊടൂ**.
- Joining starts one continuous audio stream for translated speech. Before the first reply arrives, tap **ശബ്ദം** and then **മലയാളം ശബ്ദം കേട്ടുനോക്കൂ** inside the call to test the same stream with the microphone active. The last turn stays in memory for replay until another starts or you leave.

</details>

<details>
<summary><b>If the phone link does not work</b></summary>

- Cloudflare can take a few minutes to publish a new address. Keep Kin running, because starting over requests a new address and resets the wait.
- Keep your English call open and choose **Retry phone link** on the setup page.
- **Use localhost.run for this call** is a separate option that uses [localhost.run](https://localhost.run/docs/free-tier) in place of Cloudflare. Its free addresses can change during a call.
- Links stop working when you end the session, or when the room has been empty for 15 minutes. Create fresh ones after that.
- Some networks block `trycloudflare.com`. Try mobile data.

</details>

<details>
<summary><b>Experimental: use a normal WhatsApp Web call instead</b></summary>

Choose **Use WhatsApp Web on this Mac** if the other person should answer a normal WhatsApp video call on their phone. This experimental mode requires Chrome, headphones and the [BlackHole 2ch virtual audio driver](https://existential.audio/blackhole/) on your Mac only. The driver is unnecessary for the two-phone option.

1. Install the driver once and restart. Keep your Mac’s default audio input and output on real devices.
2. Open [WhatsApp Web](https://web.whatsapp.com/) in a separate Chrome tab and start a video call. Choose **BlackHole 2ch** as WhatsApp’s microphone. If your Web build doesn’t offer device selection, use **Create call links** instead.
3. Click **Connect WhatsApp tab** in Kin. Share only the WhatsApp tab, with tab audio enabled. Allow your physical microphone. Kin processes the tab audio locally and sends only the translation of your microphone to BlackHole.
4. Stop the bridge before switching chats or leaving the call. Reset WhatsApp’s microphone to your physical device afterwards. The bridge cannot see the state of WhatsApp’s mute control or whether your WhatsApp call ended.

This route was tested with simulated audio devices. A real WhatsApp account, BlackHole installation and live video call have not been tested.

</details>

## What to expect

- **It makes mistakes.** Accents, dialects, names, numbers and mixed languages are the hardest. Confirm anything important, such as a medicine, a date or an amount of money.
- **Long sentences take longer.** Without a pause, the first words can take six seconds or more.
- **Other voices nearby are translated too.** A television or another conversation can end up in the call.
- **Two devices in one room work, but headphones are better.** Kin removes its own voice when one device hears the other. Talking over a translation in the same room can lose a sentence.
- **Weak connections are handled.** Speech has priority over video, and the picture gets smaller and slower when needed. The page retries for up to two minutes. On a brief interruption, translated replies wait up to 30 seconds for the same browser page. Up to six seconds of microphone audio can catch up if the listener stayed connected. Muting or hanging up clears that buffer.
- **The public link is temporary.** [Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) are a development service with no uptime guarantee.

## Privacy and security

- Media is encrypted with AES-GCM between each browser and the Mac, with a different key for each caller. The key is in the part of the link after `#`, which browsers do not send to the server or to Cloudflare. Cloudflare does deliver the call page itself, so you are trusting it not to alter that page.
- The Mac can read the media, because it has to translate it. This is separate from WhatsApp's own encryption. Ask both callers for consent.
- **Treat both links like passwords.** Anyone with a working link can take its empty seat. Links can stay in messages, browser history and the clipboard.
- The controls that create and end calls answer only on the Mac itself.
- Calls are not recorded. Audio, video and captions stay in memory, and the last eight turns are kept for up to three minutes to give the translator context. `.runtime/kin.log` holds errors without call text.

## Performance

[Audio call measurements](benchmarks/call-path.md) cover invitation startup, microphone signal quality, dashboard polling and a matched translation comparison.

Measured on an M5 Pro at real speed, using 21 test conversations made of synthetic voices and public recordings, three runs each. Network time is not included.

| Typical (median) time | Seconds |
|---|---|
| First translated sound, after the person starts speaking | 3.2 |
| Last translated words ready, after they stop | 0.35 |
| Translated voice finishes, after they stop | 3.5 |

In a simulated 11-minute call with both devices in one room, Kin spoke no invented lines. The version before the echo guard spoke 18. Across nine shorter calls the count went from 30 to 8.

Word errors on public recordings played through a simulated phone microphone, compared with the first version:

| Recordings | First version | Now |
|---|---|---|
| Malayalam, 120 short phrases (SMC) | 41% | 28% |
| Hindi, 40 sentences (FLEURS) | 41% | 15% |

These are simulations. Real calls with dialects, older speakers and background talk will be harder. Earlier timings and flame graphs are in [benchmarks](benchmarks).

## Development

Run these from the project folder after setup. Quit Kin first, because the tests load the same models.

```sh
.venv/bin/python -m unittest discover -v      # Engine, room and echo tests
npm ci
npm run test:audio                            # Capture, playback, echo and reconnect buffers
npx playwright install chromium webkit
npm run test:browser                          # Full calls in Chromium and WebKit
.venv/bin/python -m tests.run_reconnect       # Permissions, device loss, stalled and dropped connections
```

The browser tests use synthetic microphones and video. They have not been run against a real WhatsApp call.

| Command | Purpose |
|---|---|
| `.venv/bin/python -m tests.profile_live` | Show when each translated piece arrives |
| `.venv/bin/python -m tests.profile_speech .runtime/profile` | Time single phrases and draw a flame graph |
| `.venv/bin/python -m tests.run_browser --tunnel` | Test a call through a temporary public address |
| `.venv/bin/python -m tests.tunnel` | Check link access and that the controls stay private |

`tests/bench_live.py` and `tests/bench_report.py` time whole conversations and compare two versions.

## Model credits

- [MLX Whisper large v3 turbo](https://huggingface.co/mlx-community/whisper-large-v3-turbo) recognizes English.
- [SraVaani 1.5](https://huggingface.co/ARTPARK-IISc/SraVaani-1.5) by ARTPARK and SPIRE Lab at IISc recognizes Malayalam and Hindi on the Neural Engine, using the [Core ML conversion](https://huggingface.co/typealias/SraVaani-1.5-CoreML) by typealias (MIT).
- [Gemma 4 26B A4B](https://huggingface.co/mlx-community/gemma-4-26B-A4B-it-qat-4bit) interprets each phrase in context and translates it.
- Gala et al., [IndicTrans2](https://github.com/AI4Bharat/IndicTrans2), TMLR 2023. The [English-to-Indic](https://huggingface.co/manasdutta04/indictrans2-en-indic-dist-200M-ct2) and [Indic-to-English](https://huggingface.co/manasdutta04/indictrans2-indic-en-dist-200M-ct2) compact conversions are by manasdutta04. The larger [English-to-Indic](https://huggingface.co/AI-pro11/indictrans2-en-indic-ct2-int8) and [Indic-to-English](https://huggingface.co/AI-pro11/indictrans2-indic-en-ct2-int8) weights use the same tokenizers. These are used only on Macs without the conversation model.
- [Piper voices](https://huggingface.co/rhasspy/piper-voices) supply Amy, Arjun and Rohan. Check the individual model cards and data licenses before redistribution. This setup is for personal use.
