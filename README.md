# Kin · Live translated calls

A video call in the browser where one person speaks English and the other speaks Malayalam or Hindi. Each hears the other in their own language, a moment behind, while the other person is still talking. A Mac running Kin does the translation locally and needs to stay online with its lid open. Each invitation link sets the language of the person who opens it, on a laptop or a phone.

## First call

1. Double-click **Kin.app** in this folder. If it is already running, click **Kin → Open Kin** in the Mac menu bar. Allow a little time for the languages to load.
2. Choose **Malayalam** or **Hindi** and click **Create call links**. The Mac can join immediately. The QR code and invitation buttons appear once Kin verifies the public page. If Cloudflare is slow, keep Kin running. Starting over requests a new address and resets the wait.
3. Click **Join on this Mac** or scan the QR code with the English speaker’s phone. Check for **You · English** on the call screen. Open in Safari on iPhone or Chrome on Android. Tap **Join video call** and allow the microphone and camera. You can also choose voice only.
4. Tap **Share invite link**, choose WhatsApp and send the invitation to the other person. Return to the call page. On the Mac you can also click **Copy Malayalam invitation** or **Copy Hindi invitation** and paste that link into WhatsApp. Keep **Copy my English link** and the QR code for your device. The setup page at `127.0.0.1` works only on this Mac.
5. They open their own link in Malayalam or Hindi, tap the large purple button and allow the microphone and camera. They need no account, app or language settings. On an iPhone, open the invitation in Safari and tap **മലയാളം ശബ്ദം കേട്ടുനോക്കൂ** to hear a Malayalam sample before joining. If WhatsApp’s built-in browser cannot use the microphone, the page explains how to open the link in Safari or Chrome and offers a button to copy it. If the microphone was refused, the page shows where to switch it on.
6. Talk normally. You can both speak while a translation plays. Each finished thought is translated and spoken while the person carries on. Keep the browser in the foreground. Headphones help if there is echo.
7. Hang up on the phones. The red button asks **End the call?** first, so a stray touch cannot end it. Click **End session and disable links** on the Mac to revoke both invitations, or use **Kin → Quit Kin and end calls**. Closing just the setup tab leaves the service running. Empty rooms expire 15 minutes after the invitation is ready or the last person leaves.

WhatsApp carries the invitation. The phones join a separate video call in their browsers. Do not start a simultaneous WhatsApp call, which could take over the microphone.

If the phone link fails, keep your English call open and choose **Retry phone link** on the Mac setup page. **Use localhost.run for this call** is a separate, opt-in option. If selected, [localhost.run](https://localhost.run/docs/free-tier) serves the page and relays encrypted media in place of Cloudflare. Free addresses can rotate. Keep this Mac awake, and create fresh links if a phone loses access.

### Captions and original voice

Every call starts without captions, so nothing covers the picture. Tap **Captions** among the call buttons to show a slim strip with the last line or two that you heard. Tap it again to hide it. The choice applies to that call only.

The English speaker can also tap **Sound** and switch on **Original voice**. It plays the other person's real microphone instead of the English voice and turns captions on. The other person sees a notice while this is on. Switching it off returns to spoken English and your earlier caption choice.

### How it follows the conversation

About a second after someone starts to speak, Kin begins to interpret, and it repeats this about three times a second. A thought is passed on as soon as the next one has begun or a short pause shows that it is complete. Kin does not go word by word on purpose. In Malayalam and Hindi the word that means “not” comes at the end, so an earlier guess could say the opposite of what was meant. If the listener falls behind, the voice speeds up a little.

Kin first writes down what it heard. A language model on the Mac then reads that imperfect transcript together with the recent conversation and works out what was most likely meant. Misheard words are rounded to something that sounds similar and makes sense. For example, “the broken plat” becomes “the broken plate” after a plate was mentioned. The model is asked for casual, spoken Malayalam and Hindi, including the everyday English words people mix in. Meaningless noise triggers a request to repeat. The model can still guess wrong, so check anything important such as a medicine, a date or an amount of money.

The Mac holds up to eight delivered turns in room memory for three minutes each, including through a mute or a brief disconnection. Ending the session clears them. Kin does not write call text to disk. Errors are logged without call text in `.runtime/kin.log`.

### Check the two microphones

- On the join screen, click **Test microphone** or **മൈക്ക് പരിശോധിക്കൂ** and say a few words. This local test stops on sustained sound or after eight seconds. No test audio is saved or sent.
- Once both people join, Kin checks the two microphones automatically. Say a few words on each device. Each caller has a level meter under **Sound**, and a warning appears over the picture if nothing is heard. The Mac setup screen shows the results next to each name.
- **Mic picked up sound** means the browser detected sustained input. **Speech received** means that the Mac detected a spoken phrase. **Voice reached output** means the translated samples reached an active browser player. Only the listener can confirm that their speaker played the sound at a comfortable volume.
- If a mic is unavailable, use the restart control and allow microphone access. If you see **No sound detected yet**, try speaking close to that device and check which microphone the browser is using.

### Check sound on the iPhone

- Open the separate Malayalam invitation in Safari. Tap **മലയാളം ശബ്ദം കേട്ടുനോക്കൂ** on the join screen to hear a short sample. A speaker test is optional.
- During a call, tap **ശബ്ദം** (**Sound**). **വീണ്ടും കേൾക്കൂ** replays the last Malayalam reply, and the slider changes the voice volume on that device. You can also use the iPhone’s volume buttons while the voice is playing. Check the audio output if a Bluetooth device is connected. If sound is interrupted, tap **ശബ്ദത്തിനായി ഇവിടെ തൊടൂ**.
- Joining starts one continuous audio stream for translated speech. Before the first reply arrives, tap **ശബ്ദം** and then **മലയാളം ശബ്ദം കേട്ടുനോക്കൂ** inside the call to test the same stream with the microphone active. The last turn stays in memory for replay until another starts or you leave.

### Instructions you can send with the link

**മലയാളം**  
ലിങ്ക് തുറന്ന് **വീഡിയോ കോൾ തുടങ്ങാം** എന്ന ബട്ടൺ അമർത്തൂ. മൈക്കും ക്യാമറയും ഉപയോഗിക്കാൻ അനുമതി നൽകൂ. മലയാളത്തിൽ സംസാരിച്ചാൽ മതി. മറുപടിയും മലയാളത്തിൽ കേൾക്കാം.

**हिंदी**  
लिंक खोलकर **वीडियो कॉल से जुड़ें** दबाएँ। माइक्रोफ़ोन और कैमरा इस्तेमाल करने की अनुमति दें। हिंदी में बोलें। जवाब भी हिंदी में सुनाई देगा।

### Try the voices

[English and Malayalam](examples/Malayalam.wav) · [English and Hindi](examples/Hindi.wav)

These examples play a synthetic English sentence, its translation, a synthetic response and the English translation of that response.

## What to expect

- Kin works on speech in 0.3 second steps. A pause of about 0.2 seconds passes on a complete thought. An unfinished one waits until a pause of 0.56 seconds in English or 0.7 seconds in Malayalam and Hindi. A pause never cuts off recognition of the rest of the sentence. At twelve seconds a turn is split at its quietest moment. Each phone uses its own invitation to identify the speaker. A language check helps reject sound from the wrong phone, but it can make mistakes. If testing side by side, use headphones and separate the phones.
- A translated reply waits for up to five seconds while you are still speaking, so it does not talk over you.
- Speech recognition and translation can make mistakes, particularly with accents, names, numbers and mixed languages. Your own transcript is never displayed.
- Kin keeps both microphones open during playback unless someone taps **Mic on** to switch it off. A red bar then says so, and tapping it switches the mic back on. Each device compares its microphone input with its own translated audio to reduce echo. The Mac also checks whether either microphone can hear the other device. If it can, it leaves out Kin’s own voice, so two devices can share a room, though headphones still work best. **Skip** stops just the current spoken translation. You can reply without pressing it.
- The browser relays compressed video at up to eight frames per second, with a maximum long side of 512 pixels. Speech is compressed to a quarter of its size and has priority. On a weak connection the picture becomes smaller and slower. If a connection drops, the page reconnects on its own for up to two minutes. It then sends the last six seconds of speech and plays replies from the previous 30 seconds. One caller's bad connection does not hold up the other. If a link expired, create fresh links.
- Phones need no paid API or app. The installed models are local. For remote access Kin uses a [temporary Cloudflare Quick Tunnel](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/), a development service with no uptime guarantee. A network that blocks trycloudflare.com can prevent connections.
- Ask both callers for consent. The Mac receives and processes both callers’ speech and video. Kin encrypts the media between each browser and the Mac using a separate link key for each caller. The Mac can read the media. This is outside WhatsApp’s call encryption. Cloudflare serves the page and relays network traffic. Treat both links as private access credentials. Anyone with an unexpired link can join its vacant seat. Call audio, captions and video are held in memory. The app does not save recordings or transcripts. Links can remain in browser history, messages or the clipboard.

## Optional WhatsApp Web route on Mac

Choose **Use WhatsApp Web on this Mac** if the other person should answer a normal WhatsApp video call on their phone. This experimental mode requires Chrome, headphones and the [BlackHole 2ch virtual audio driver](https://existential.audio/blackhole/) on your Mac only. The driver is unnecessary for the two-phone option.

1. Install the driver once and restart. Keep your Mac’s default audio input and output on real devices.
2. Open [WhatsApp Web](https://web.whatsapp.com/) in a separate Chrome tab and start a video call. Choose **BlackHole 2ch** as WhatsApp’s microphone. If your Web build doesn’t offer device selection, use **Create call links** instead.
3. Click **Connect WhatsApp tab** in Kin. Share only the WhatsApp tab, with tab audio enabled. Allow your physical microphone. Kin processes the tab audio locally and sends only the translation of your microphone to BlackHole.
4. Stop the bridge before switching chats or leaving the call. Reset WhatsApp’s microphone to your physical device afterwards. The bridge cannot see the state of WhatsApp’s mute control or whether your WhatsApp call ended.

This route was tested with simulated audio devices. A real WhatsApp account, BlackHole installation and live video call have not been tested.

## Rebuild and test on Apple silicon

Keep the launcher inside the project folder. The local build uses Python 3.11, Apple's Swift compiler, a Metal-capable Mac running macOS 15 or later, and roughly 20 GB for the environment and language models. Kin uses about 17 GB of memory. The conversation model needs a Mac with at least 32 GB. Smaller Macs translate at each pause instead of live. Setup installs smaller phrase translation models on other Macs, which do not use the conversation as well. Double-click **Setup.command** for a fresh checkout. It creates the virtual environment, downloads the pinned weights and tunnel helper, verifies the files, builds the app and opens it. It requires no WhatsApp credentials. Existing incorrect model files should be moved out of the models folder before rerunning setup.

For development, run these from the project root after setup.

```sh
.venv/bin/python -m unittest discover -v
npm ci
npm run test:audio
npx playwright install chromium webkit
.venv/bin/python -m tests.samples
.venv/bin/python -m tests.run_browser
.venv/bin/python -m tests.run_reconnect
```

Run `.venv/bin/python -m tests.profile_speech .runtime/profile` to time eight synthesized phrases twice after warmup and generate a wall-clock flame graph from a third pass. The graph measures selected functions. MLX evaluates lazily, so the language detection bar includes shared encoder work. Hover on a bar to read its full duration.

Processing time for isolated phrases, before live interpretation was added, is in [context.txt](benchmarks/context.txt) with its [graph](benchmarks/context.svg). Earlier versions are kept for comparison ([before](benchmarks/before.txt), [after](benchmarks/after.txt), [quality](benchmarks/quality.txt)). These figures exclude pause detection, network time and playback.

Measured in a local room at real speed on an M5 Pro with synthesized voices, the last translated words arrive about 0.4 seconds after the speaker stops. The first version took about 1.5 seconds. In longer speech the first thought is heard two to three seconds in, while the speaker continues. [live.txt](benchmarks/live.txt) lists when each piece arrived. Run `.venv/bin/python -m tests.profile_live` to repeat it. On public recordings of real speakers played through a simulated phone microphone, word errors fell from 41% to 28% for 120 short Malayalam phrases (SMC corpus) and from 41% to 15% for 40 Hindi sentences (FLEURS). Of 30 synthesized everyday sentences with added room noise, the previous version kept the meaning of 19 and this one of 30. Real calls with older speakers, dialects and background talk will be harder.

The audio tests check echo removal and preservation of overlapping speech. The browser test uses synthetic microphones and canvas video in Chromium and mobile-sized WebKit. It checks denied access, silent input, mic recovery, captions that start off and stay small, rendered video, mute, camera toggling, hangup and simulated WhatsApp Web routing. It also measures the volume boost and transcribes both listeners’ output, including a test where both callers speak over translated playback with simulated speakerphone echo. The subtitle tests check that original audio starts during the phrase, that the English translation appears without a second voice and that changing modes preserves translated speech in the other direction.

To run the optional remote Malayalam smoke test, use `.venv/bin/python -m tests.run_browser --tunnel`. This creates a temporary public endpoint and closes it when the test finishes. The separate `.venv/bin/python -m tests.tunnel` checks link access and isolation of the local controls.

### Model credits

- [MLX Whisper large v3 turbo](https://huggingface.co/mlx-community/whisper-large-v3-turbo) recognizes English.
- [SraVaani 1.5](https://huggingface.co/ARTPARK-IISc/SraVaani-1.5) by ARTPARK and SPIRE Lab at IISc recognizes Malayalam and Hindi on the Neural Engine, using the [Core ML conversion](https://huggingface.co/typealias/SraVaani-1.5-CoreML) by typealias (MIT).
- [Gemma 4 26B A4B](https://huggingface.co/mlx-community/gemma-4-26B-A4B-it-qat-4bit) interprets each phrase in context and translates it.
- Gala et al., [IndicTrans2](https://github.com/AI4Bharat/IndicTrans2), TMLR 2023. The [English-to-Indic](https://huggingface.co/manasdutta04/indictrans2-en-indic-dist-200M-ct2) and [Indic-to-English](https://huggingface.co/manasdutta04/indictrans2-indic-en-dist-200M-ct2) compact conversions are by manasdutta04. The larger [English-to-Indic](https://huggingface.co/AI-pro11/indictrans2-en-indic-ct2-int8) and [Indic-to-English](https://huggingface.co/AI-pro11/indictrans2-indic-en-ct2-int8) weights use the same tokenizers. These are used only on Macs without the conversation model.
- [Piper voices](https://huggingface.co/rhasspy/piper-voices) supply Amy, Arjun and Rohan. Check the individual model cards and data licenses before redistribution. This setup is for personal use.
