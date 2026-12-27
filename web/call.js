import {Channel, AudioBus, MicCheck, invite, microphone, stopStream} from './media.js';
import {PhoneVoice} from './voice.js';

const $ = id => document.getElementById(id);
const labels = {
  en: {
    recent:'Recent replies', close:'Close', larger:'Larger captions',
    testMic:'Test microphone', stopTest:'Stop test', checking:'Say a few words', detected:'Mic picked up sound',
    quiet:'No sound detected. Check your mic.', missing:'Mic unavailable', volume:'Voice volume',
    testVoice:'Test English voice', replay:'Play again', testError:'Check the media volume and open in Safari or Chrome.',
    restoreMic:'Tap to restart microphone', heard:'Sent to Grandma',
    title:'Family call', intro:'Speak English. You’ll hear replies in English unless you turn on her original voice.',
    join:'Join video call', voice:'Join with voice only', notice:'This call opens in your browser. Your family’s Mac translates the audio and relays video. Kin saves no recording.',
    name:'You · English', speaker:'Grandma', interrupt:'Skip this reply', waiting:'Waiting for family', ready:'Connected', otherMuted:'Other mic off', muted:'Mic off',
    share:'Share her link', copied:'Link copied. Paste it in WhatsApp.', connecting:'Connecting…',
    working:'Translating…', unclear:'Please say that again', busy:'Please pause a moment', error:'Please repeat that phrase',
    mic:'Mute', unmute:'Unmute', cam:'Video off', show:'Video on', hang:'End', left:'Waiting for them to rejoin',
    ended:'Call ended', reconnect:'Connection lost. Join again.', expired:'This link expired. Ask for a new one.',
    denied:'Allow microphone access in Safari or Chrome, then try again.', camera:'Camera unavailable. Voice still works.',
    duplicate:'Already open on another device.', restore:'Tap to resume sound',
    talking:'Grandma is talking…', weak:'Weak connection', lost:'Reconnecting…'
  },
  ml: {
    recent:'മുൻ മറുപടികൾ', close:'അടയ്ക്കൂ', larger:'അക്ഷരം വലുതാക്കൂ',
    testMic:'മൈക്ക് പരിശോധിക്കൂ', stopTest:'നിർത്തുക', checking:'ഒന്ന് സംസാരിക്കൂ', detected:'മൈക്കിൽ ശബ്ദം കിട്ടി',
    quiet:'ശബ്ദം കിട്ടിയില്ല. മൈക്ക് നോക്കൂ.', missing:'മൈക്ക് ലഭ്യമല്ല', volume:'ശബ്ദം',
    testVoice:'മലയാളം ശബ്ദം കേട്ടുനോക്കൂ', replay:'വീണ്ടും കേൾക്കൂ', testError:'ശബ്ദം കൂട്ടി Safari അല്ലെങ്കിൽ Chrome തുറക്കൂ.',
    restoreMic:'മൈക്ക് വീണ്ടും ഓണാക്കൂ', heard:'അയച്ചു',
    title:'കുടുംബ കോൾ', intro:'മലയാളത്തിൽ സംസാരിക്കൂ. മറുപടി മലയാളത്തിൽ കേൾക്കാം. മൈക്കും ക്യാമറയും ഓണാക്കാൻ ചോദിച്ചാൽ സമ്മതിക്കൂ.',
    join:'വീഡിയോ കോൾ തുടങ്ങാം', voice:'ശബ്ദം മാത്രം മതി', notice:'ഈ കോൾ ബ്രൗസറിലാണ്. കുടുംബത്തിലെ കമ്പ്യൂട്ടർ ശബ്ദം വിവർത്തനം ചെയ്യുകയും വീഡിയോ കൈമാറുകയും ചെയ്യും. അവർക്ക് നിങ്ങളുടെ ശബ്ദം നേരിട്ട് കേൾക്കാനും കഴിയും. കോൾ റെക്കോർഡ് ചെയ്യില്ല.',
    liveNotice:'അവർ നിങ്ങളുടെ ശബ്ദം നേരിട്ട് കേൾക്കുന്നു',
    name:'നിങ്ങൾ · മലയാളം', speaker:'അവർ പറഞ്ഞത്', interrupt:'ഇത് നിർത്തൂ', waiting:'കാത്തിരിക്കുന്നു', ready:'കണക്റ്റായി', otherMuted:'അവരുടെ മൈക്ക് ഓഫ്', muted:'മൈക്ക് ഓഫ്',
    connecting:'കണക്റ്റ് ചെയ്യുന്നു…', working:'മൊഴിമാറ്റുന്നു…', unclear:'ഒന്നുകൂടി പറയാമോ?', busy:'ഒന്ന് നിൽക്കണേ', error:'വീണ്ടും പറയൂ',
    mic:'മൈക്ക് ഓഫ്', unmute:'മൈക്ക് ഓൺ', cam:'വീഡിയോ ഓഫ്', show:'വീഡിയോ ഓൺ', hang:'നിർത്തുക', left:'വീണ്ടും ചേരാൻ കാത്തിരിക്കുന്നു',
    ended:'കോൾ അവസാനിച്ചു', reconnect:'ബന്ധം നഷ്ടപ്പെട്ടു. വീണ്ടും ചേരൂ.', expired:'പുതിയ ലിങ്ക് ചോദിക്കൂ.',
    denied:'Safari അല്ലെങ്കിൽ Chrome തുറന്ന് മൈക്കിന് അനുമതി നൽകൂ.', camera:'ക്യാമറ ലഭ്യമല്ല. സംസാരിക്കാം.',
    duplicate:'മറ്റൊരു ഫോണിൽ തുറന്നിട്ടുണ്ട്.', restore:'ശബ്ദത്തിനായി ഇവിടെ തൊടൂ',
    talking:'അവർ സംസാരിക്കുന്നു…', weak:'നെറ്റ്‌വർക്ക് കുറവാണ്', lost:'വീണ്ടും കണക്റ്റ് ചെയ്യുന്നു…'
  },
  hi: {
    recent:'पिछले जवाब', close:'बंद करें', larger:'बड़े अक्षर',
    testMic:'माइक जाँचें', stopTest:'जाँच रोकें', checking:'कुछ बोलें', detected:'माइक में आवाज़ आई',
    quiet:'आवाज़ नहीं आई। माइक जाँचें।', missing:'माइक उपलब्ध नहीं है', volume:'आवाज़',
    testVoice:'हिंदी की आवाज़ सुनें', replay:'फिर से सुनें', testError:'आवाज़ बढ़ाएँ और Safari या Chrome खोलें।',
    restoreMic:'माइक फिर चालू करें', heard:'भेज दिया',
    title:'परिवार की कॉल', intro:'हिंदी में बात कीजिए। जवाब भी हिंदी में सुनाई देगा। पूछने पर माइक और कैमरा चालू कर दें।',
    join:'वीडियो कॉल से जुड़ें', voice:'बिना वीडियो के बात करें', notice:'यह कॉल ब्राउज़र में होगी। परिवार का कंप्यूटर आवाज़ का अनुवाद करेगा और वीडियो भेजेगा। वे आपकी असली आवाज़ भी सुन सकते हैं। कॉल रिकॉर्ड नहीं होगी।',
    liveNotice:'वे आपकी असली आवाज़ सुन रहे हैं',
    name:'आप · हिंदी', speaker:'उन्होंने कहा', interrupt:'यह जवाब छोड़ें', waiting:'इंतज़ार है', ready:'जुड़ गए', otherMuted:'उनका माइक बंद है', muted:'माइक बंद है',
    connecting:'जोड़ रहे हैं…', working:'अनुवाद हो रहा है…', unclear:'फिर से कहेंगे?', busy:'थोड़ा रुकें', error:'फिर से कहेंगे?',
    mic:'माइक बंद', unmute:'माइक चालू', cam:'वीडियो बंद', show:'वीडियो चालू', hang:'काटें', left:'फिर से जुड़ने का इंतज़ार है',
    ended:'कॉल खत्म हुई', reconnect:'संपर्क टूट गया। फिर जुड़ें।', expired:'नया लिंक माँगें।',
    denied:'Safari या Chrome में माइक्रोफ़ोन इस्तेमाल करने की अनुमति दें।', camera:'कैमरा उपलब्ध नहीं है। आवाज़ चालू है।',
    duplicate:'दूसरे फ़ोन पर पहले से खुला है।', restore:'आवाज़ के लिए यहाँ दबाएँ',
    talking:'वे बोल रहे हैं…', weak:'नेटवर्क कमज़ोर है', lost:'फिर से जोड़ रहे हैं…'
  }
};

let link;
try { link = invite(location.href); } catch {}
const lang = link?.role === 'family' ? link.lang : 'en';
const t = labels[lang];
document.documentElement.lang = lang;
document.title = 'Kin · ' + t.title;
$('greeting').textContent = link?.lang === 'hi' ? 'नमस्ते' : 'നമസ്കാരം';
for (const key of ['title','intro','join','voice','notice','share','restore','speaker','interrupt','replay','testVoice']) $(key).textContent = t[key] || '';
$('language').textContent = t.name;
$('hang').querySelector('span').textContent = t.hang;
if (!link) {
  $('intro').textContent = 'Open the full invitation from your family to join.';
  for (const id of ['join', 'voice', 'notice']) $(id).hidden = true;
}

let call;
const english = link?.role === 'me';
function setListening(original) {
  if (!english) return;
  $('original').checked = $('liveVoice').checked = original;
  $('testVoice').hidden = original;
  $('stage').classList.toggle('subtitled',original);
  $('speaker').textContent = original ? 'Grandma · English subtitles' : t.speaker;
  if (!call) {
    stopPreview();
    return;
  }
  call.original = original;
  call.liveOutput = false;
  call.voice.clear();
  resetReplies();
  if (call.joined) call.channel.send(original ? 'original' : 'translated');
  call.voice.enable();
  update();
}
if (english) {
  $('voiceChoice').hidden = $('liveChoice').hidden = false;
  for (const id of ['original','liveVoice']) {
    $(id).onchange = () => {
      setListening($(id).checked);
      try { localStorage.setItem('originalVoice',String($(id).checked)); } catch {}
    };
  }
}
// Language comes from the invite, independently of the device or volume.
const volume = $('volume');
volume.setAttribute('aria-label',t.volume);
volume.title = t.volume;
try {
  const saved = Number(localStorage.getItem('voiceVolume'));
  if (saved >= 0.5 && saved <= 3.5) volume.value = String(saved);
} catch {}
volume.oninput = () => {
  call?.voice.setVolume(volume.valueAsNumber);
  try { localStorage.setItem('voiceVolume',volume.value); } catch {}
};
const initialSession = navigator.audioSession?.type || 'auto';
function setSession(type) {
  try {
    if (navigator.audioSession && navigator.audioSession.type !== type)
      navigator.audioSession.type = type;
  } catch { /* Older WebKit versions choose their own audio category. */ }
}
let preview, micTest;
function stopMicTest(result = '') {
  if (micTest) {
    clearTimeout(micTest.timer);
    stopStream(micTest.stream);
    micTest.bus.close();
    micTest = null;
    setSession(initialSession);
  }
  $('testMic').textContent = t.testMic;
  $('micResult').textContent = result;
  $('micResult').classList.toggle('passed', result === t.detected);
}
async function testMic() {
  if (call) return;
  if (micTest) return stopMicTest();
  stopPreview();
  $('error').textContent = '';
  setSession('play-and-record');
  const test = micTest = {bus:new AudioBus(), check:new MicCheck()};
  $('testMic').textContent = t.stopTest;
  $('micResult').textContent = t.checking;
  $('micResult').classList.remove('passed');
  try {
    const ready = test.bus.context.resume();
    const stream = await navigator.mediaDevices.getUserMedia(microphone);
    if (test !== micTest) return stopStream(stream);
    test.stream = stream;
    test.timer = setTimeout(() => {
      if (test === micTest) stopMicTest(t.quiet);
    },8000);
    await ready;
    if (test !== micTest) return;
    await test.bus.capture(stream, data => {
      if (test !== micTest) return;
      test.check.feed(new Int16Array(data));
      if (test.check.heard) stopMicTest(t.detected);
    });
  } catch {
    if (test === micTest) stopMicTest(t.denied);
  }
}
function stopPreview() {
  if (!preview) return;
  preview.voice.close();
  preview.bus.close();
  preview = null;
  setSession(initialSession);
}
async function testSpeaker() {
  if (!link) return;
  const current = call;
  let voice;
  if (current) {
    voice = current.voice;
  } else {
    stopMicTest();
    stopPreview();
    $('error').textContent = '';
    setSession('playback');
    const bus = new AudioBus();
    voice = new PhoneVoice(bus, () => {
      if (voice.blocked && !call) $('error').textContent = t.testError;
    }, () => {},volume.valueAsNumber);
    preview = {voice,bus};
  }
  const ready = voice.enable();
  try {
    const response = await fetch('/voice-' + lang + '.wav');
    if (!response.ok) throw Error('voice');
    // The bundled checks have the same signed PCM format as a translated reply.
    const data = await response.arrayBuffer();
    if (!await ready || voice.closed || current !== call || voice.active) return;
    voice.start({samples:new Int16Array(data,44),preview:true});
  } catch {
    if (call) hint(t.testError);
    else $('error').textContent = t.testError;
  }
}
if (link) {
  $('testMic').hidden = false;
  $('testMic').textContent = t.testMic;
  $('testMic').onclick = testMic;
  $('testVoice').hidden = false;
  $('testVoice').onclick = testSpeaker;
  if (english) {
    let saved = false;
    try { saved = localStorage.getItem('originalVoice') === 'true'; } catch {}
    setListening(saved);
  } else $('liveNotice').textContent = t.liveNotice;
}
const canvas = document.createElement('canvas');
const draw = canvas.getContext('2d', {alpha:false});
function clearRemote() {
  $('remote').hidden = true;
  URL.revokeObjectURL($('remote').src);
  $('remote').removeAttribute('src');
}
function update() {
  if (!call) return;
  $('stage').dataset.link = call.link;
  $('status').textContent = call.link === 'lost' ? t.lost : call.ready && call.link === 'weak' ? t.weak
    : !call.ready ? (call.joined ? t.waiting : t.connecting)
    : call.muted ? t.muted : call.otherMuted ? t.otherMuted : t.ready;
  $('mic').setAttribute('aria-pressed', String(call.muted));
  $('mic').querySelector('span').textContent = call.muted ? t.unmute : t.mic;
  $('cam').setAttribute('aria-pressed', String(!call.video));
  $('cam').querySelector('span').textContent = call.video ? t.cam : t.show;
  $('self').hidden = !call.video;
  $('share').hidden = !call.invite || call.ready;
  $('waiting').hidden = call.ready && !$('remote').hidden;
  $('waitTitle').textContent = call.ready ? '' : call.left ? t.left : t.waiting;
  const live = call.mic?.getAudioTracks()[0];
  const lostMic = !call.muted && !call.recovering && (!live || live.muted || live.readyState !== 'live' ||
    performance.now() - call.lastFrame > 1800);
  $('restore').hidden = call.voice.starting ||
    (!lostMic && !call.voice.blocked && call.audio.context.state === 'running');
  $('restore').textContent = lostMic && !call.voice.blocked ? t.restoreMic : t.restore;
  const input = call.muted ? 'muted' : lostMic ? 'missing' : call.check.status;
  if (call.input !== input) {
    $('micState').textContent = t[input];
    $('micCheck').dataset.state = input;
    call.input = input;
  }
  $('level').value = call.muted || lostMic ? 0 : call.check.level;
  $('liveNotice').hidden = english || !call.ready || !call.liveListener || call.muted;
  $('speaker').classList.toggle('playing',call.voice.speaking);
  if (call.original && call.ready && !call.liveOutput && call.voice.audible()) {
    call.liveOutput = true;
    call.channel.send('orendered');
  }
  // Only status codes travel to the Mac dashboard. No test audio or text.
  if (call.joined && call.reported !== input) {
    call.reported = input;
    call.channel.send('i' + input);
  }
  if (call.joined && call.voice.blocked && !call.reportedBlock) {
    call.channel.send('oblocked');
    call.reportedBlock = true;
  } else if (!call.voice.blocked) call.reportedBlock = false;
  $('interrupt').hidden = call.original || !call.voice.active || call.voice.blocked;
  $('replay').hidden = call.original || !!call.voice.active || call.voice.blocked;
  $('replay').textContent = call.voice.last ? t.replay : t.testVoice;
  $('mic').classList.toggle('hearing', !call.muted && performance.now() < call.speakingUntil);
}
function hint(text, busy = 0) {
  clearTimeout(call.timer);
  $('hint').textContent = text;
  $('hint').classList.toggle('thinking',busy > 0);
  call.timer = setTimeout(() => {
    $('hint').textContent = '';
    $('hint').classList.remove('thinking');
  }, busy || 4000);
}
$('larger').setAttribute('aria-label',t.larger);
$('larger').onclick = () => {
  const large = $('captions').classList.toggle('large');
  $('larger').setAttribute('aria-pressed', String(large));
  $('larger').textContent = large ? 'A−' : 'A+';
};
function renderReplies() {
  const expanded = $('recent').getAttribute('aria-expanded') === 'true';
  const lines = call?.lines || [];
  $('recent').hidden = !expanded && lines.length <= ($('speech').textContent ? 1 : 0);
  $('recent').textContent = expanded ? t.close : t.recent;
  $('recentLines').hidden = !expanded;
  $('recentLines').replaceChildren();
  if (expanded) {
    for (const line of lines.slice(0, $('speech').textContent ? -1 : lines.length)) {
      const item = document.createElement('div');
      item.textContent = line;
      $('recentLines').append(item);
    }
    $('recentLines').hidden = !$('recentLines').childElementCount;
  }
  $('captions').hidden = $('speaker').hidden = !expanded && !$('speech').textContent;
  $('recentLines').scrollTop = $('recentLines').scrollHeight;
}
$('recent').onclick = () => {
  $('recent').setAttribute('aria-expanded', String($('recent').getAttribute('aria-expanded') !== 'true'));
  renderReplies();
};
function resetReplies() {
  call.lines = [];
  call.lastReply = null;
  $('recent').setAttribute('aria-expanded','false');
  clearCaption();
}
function clearCaption() {
  clearTimeout(call?.captionTimer);
  $('speech').textContent = '';
  renderReplies();
}
function showReply(c, reply) {
  if (c !== call) return;
  clearTimeout(c.captionTimer);
  if ($('hint').textContent === t.talking) hint('');
  if (c.lastReply !== reply) {
    c.lines = [...(c.lines || []).slice(-2), reply.text];
    c.lastReply = reply;
  }
  $('speech').textContent = reply.text;
  $('speech').scrollTop = 0;
  renderReplies();
  if (!c.original) c.channel.send('orendered');
  const duration = c.original ? Math.max(5500, reply.text.length * 75)
    : 3000 + 1000 * reply.samples.length / 22050;
  c.captionTimer = setTimeout(clearCaption, duration);
}
function finish(reason) {
  const current = call;
  if (!current) return;
  resetReplies();
  $('interrupt').hidden = $('replay').hidden = true;
  call = null;
  clearInterval(current.monitor);
  current.voice.close();
  clearInterval(current.videoTimer);
  clearTimeout(current.timer);
  clearTimeout(current.timeout);
  current.wake?.release().catch(()=>{});
  current.channel.close();
  current.audio.close();
  stopStream(current.mic);
  stopStream(current.video);
  setSession(initialSession);
  $('self').srcObject = null;
  clearRemote();
  $('stage').hidden = true;
  $('lobby').hidden = false;
  $('copyBox').hidden = true;
  $('copyBox').value = '';
  for (const id of ['speech','hint','shareStatus']) $(id).textContent = '';
  $('hint').classList.remove('thinking');
  $('join').disabled = $('voice').disabled = false;
  $('error').textContent = reason;
}
function onEvent(e) {
  if (e.type === 'invite' && english) call.invite = e.invite;
  if (e.type === 'joined') {
    clearTimeout(call.timeout);
    call.joined = true;
    call.ready = call.liveListener = false;
    call.reported = null;
    call.invite = e.invite;
    if (call.original) call.channel.send('original');
    if (call.muted) call.channel.send('m');
  }
  if (e.type === 'ready') {
    if (!call.left) call.check.reset();
    call.ready = true;
    call.otherMuted = e.muted;
    $('shareStatus').textContent = '';
    $('copyBox').hidden = true;
  }
  if (e.type === 'left') {
    call.ready = false;
    call.left = true;
    call.liveListener = call.liveOutput = false;
    // They may be back in a moment. Let the current reply finish.
    if (call.original) call.voice.clear();
    hint('');
    clearRemote();
  }
  if (e.type === 'link') call.link = e.link;
  if (e.type === 'speaking' && call.ready) hint(t.talking,12000);
  if (e.type === 'listening') call.liveListener = e.original;
  if (e.type === 'mute') {
    call.otherMuted = e.muted;
    if (e.muted && call.original) call.voice.clear();
  }
  if (e.type === 'video') {
    const old = $('remote').src;
    $('remote').src = URL.createObjectURL(new Blob([e.bytes], {type:'image/jpeg'}));
    $('remote').hidden = false;
    if (old) URL.revokeObjectURL(old);
  }
  if (e.type === 'cameraOff') clearRemote();
  if (e.type === 'original') {
    if (call.original && call.ready && !call.otherMuted) call.voice.live(e.samples);
    return;
  }
  if (e.type === 'subtitle' && call.original && call.ready) showReply(call,e);
  if (e.type === 'sound' && !call.original && call.ready) {
    call.voice.receive(e);
  }
  if (e.type === 'working') hint(t.working,8000);
  if (['busy','unclear','error'].includes(e.type)) hint(t[e.type]);
  if (e.type === 'sent') hint(t.heard);
  update();
}
async function sendFrame(c) {
  const video = $('self');
  if (c.sending || !c.ready || c.link === 'lost' || !c.video || video.readyState < 2 || !video.videoWidth) return;
  // Speech comes first. Shrink and slow the picture as the connection weakens.
  const [size,quality,gap] = [[512,0.56,0],[384,0.45,240],[256,0.4,950]][c.channel.pace || 0];
  if (performance.now() - (c.pictured || 0) < gap) return;
  c.pictured = performance.now();
  c.sending = true;
  try {
    const scale = Math.min(1, size / Math.max(video.videoWidth, video.videoHeight));
    canvas.width = Math.round(video.videoWidth * scale);
    canvas.height = Math.round(video.videoHeight * scale);
    draw.drawImage(video, 0, 0, canvas.width, canvas.height);
    const frame = await new Promise(done => canvas.toBlob(done, 'image/jpeg', quality));
    if (frame && frame.size < 64000 && call === c && c.video && c.ready)
      c.channel.send('v', await frame.arrayBuffer());
  } finally { c.sending = false; }
}
async function showCamera(c, video) {
  c.video = video;
  $('self').hidden = false;
  $('self').srcObject = video;
  $('self').muted = true;
  await $('self').play();
  video.getVideoTracks()[0].onended = () => {
    if (call === c && c.video === video) toggleCamera(c);
  };
}
const camera = {facingMode:'user', width:{ideal:640}, height:{ideal:480}, frameRate:{ideal:15}};
async function toggleCamera(c) {
  if (c.requesting) return;
  if (c.video) {
    c.video.getVideoTracks()[0].onended = null;
    stopStream(c.video);
    c.video = null;
    $('self').srcObject = null;
    c.channel.send('c');
  } else {
    c.requesting = true;
    try {
      const video = await navigator.mediaDevices.getUserMedia({video:camera});
      if (call !== c) return stopStream(video);
      await showCamera(c,video);
    } catch {
      if (call === c) { stopStream(c.video); c.video = null; hint(t.camera); }
    } finally { c.requesting = false; }
  }
  update();
}
async function wake(c) {
  try {
    const lock = await navigator.wakeLock.request('screen');
    if (call === c) c.wake = lock;
    else lock.release();
  } catch {}
}
async function attachMic(c, stream) {
  if (call !== c || c.muted) return stopStream(stream);
  stopStream(c.mic);
  c.mic = stream;
  const track = stream.getAudioTracks()[0];
  track.enabled = !c.muted;
  track.onmute = track.onunmute = track.onended = update;
  c.lastFrame = performance.now();
  await c.audio.capture(stream, data => {
    if (call !== c || stream !== c.mic) return;
    c.lastFrame = performance.now();
    if (c.muted) return;
    const samples = new Int16Array(data);
    c.check.feed(samples);
    if (c.check.talking) c.speakingUntil = c.lastFrame + 450;
    if (c.ready) c.channel.send('a',data);
  },c.voice.output);
}
async function recover(c, manual=false) {
  if (c !== call || c.recovering) return;
  c.recovering = true;
  try {
    if (c.voice.blocked && c.voice.active && manual) {
      c.voice.resume();
      return;
    }
    if (!c.muted) setSession('play-and-record');
    if (!c.voice.active && (manual || !c.voice.running)) c.voice.resume();
    if (c.audio.context.state !== 'running') {
      await Promise.race([c.audio.context.resume(), new Promise(r => setTimeout(r,700))]);
    }
    const track = c.mic?.getAudioTracks()[0];
    if (c !== call || c.muted) return;
    if (!track || track.muted || track.readyState !== 'live' || performance.now() - c.lastFrame > 1800) {
      await attachMic(c, await navigator.mediaDevices.getUserMedia(microphone));
    }
  } catch { if (manual && call === c) hint(t.denied); }
  finally { c.recovering = false; update(); }
}
async function start(video) {
  if (call) return;
  $('join').disabled = $('voice').disabled = true;
  $('error').textContent = t.connecting;
  stopMicTest();
  stopPreview();
  setSession('play-and-record');
  const c = call = {audio:new AudioBus(),check:new MicCheck(), muted:false, ready:false,
    speakingUntil:0, link:'good', original:english && $('original').checked};
  c.voice = new PhoneVoice(c.audio, update, reply => showReply(c,reply), volume.valueAsNumber,
    () => !c.muted && performance.now() < c.speakingUntil);
  c.channel = new Channel(location.href, e => { if (call === c) onEvent(e); },
    code => { if (call === c) finish(code === 4001 ? t.duplicate : [4000,4003].includes(code) ? t.expired : t.reconnect); }, true);
  try {
    // Unlock the output in the Join tap, before permission prompts.
    c.voice.enable();
    let media;
    try {
      media = await navigator.mediaDevices.getUserMedia({...microphone,video:video ? camera : false});
    } catch (err) {
      if (!video || call !== c) throw err;
      media = await navigator.mediaDevices.getUserMedia(microphone);
    }
    if (call !== c) return stopStream(media);
    setSession('play-and-record');
    const cameraTrack = media.getVideoTracks()[0];
    if (cameraTrack) c.video = new MediaStream([cameraTrack]);
    await attachMic(c, new MediaStream(media.getAudioTracks()));
    if (call !== c) return;
    c.check.reset();
    $('lobby').hidden = true;
    $('stage').hidden = false;
    c.audio.context.onstatechange = () => {
      if (call !== c) return;
      if (c.audio.context.state !== 'running' && !c.voice.starting) c.voice.pause();
      else update();
    };
    c.voice.enable();
    c.monitor = setInterval(update, 200);
    update();
    c.timeout = setTimeout(() => { if (call === c) finish(t.reconnect); }, 16000);
    await c.channel.open();
    if (call !== c) return;
    wake(c);
    c.videoTimer = setInterval(() => sendFrame(c), 125);
    if (c.video) {
      try { await showCamera(c, c.video); }
      catch { if (call === c) {stopStream(c.video); c.video = null; hint(t.camera);} }
    } else if (video) hint(t.camera);
  } catch (err) {
    const device = ['NotAllowedError','NotFoundError','NotReadableError','OverconstrainedError','SecurityError'].includes(err?.name);
    if (call === c) finish(device || !navigator.mediaDevices ? t.denied : t.reconnect);
  }
}
$('join').onclick = () => start(true);
$('voice').onclick = () => start(false);
$('hang').onclick = () => finish(t.ended);
$('interrupt').onclick = () => {
  call.voice.skip();
  if (!call.voice.active) clearCaption();
};
$('mic').onclick = () => {
  call.muted = !call.muted;
  call.check.reset();

  const track = call.mic?.getAudioTracks()[0];
  if (track) track.enabled = !call.muted;
  else if (!call.muted) recover(call,true);
  call.channel.send(call.muted ? 'm' : 'u');
  update();
};
$('cam').onclick = () => toggleCamera(call);
$('restore').onclick = () => recover(call,true);
$('replay').onclick = () => call.voice.last ? call.voice.replay() : testSpeaker();
$('share').onclick = async () => {
  const url = call.invite;
  try {
    if (navigator.share) await navigator.share({title:'Kin', url});
    else {
      await navigator.clipboard.writeText(url);
      $('shareStatus').textContent = t.copied;
    }
  } catch (e) {
    if (e.name === 'AbortError') return;
    $('copyBox').hidden = false;
    $('copyBox').value = url;
    $('copyBox').select();
  }
};
addEventListener('pagehide', () => { stopMicTest(); stopPreview(); finish(t.ended); });
addEventListener('online', () => call?.channel.wake());
document.addEventListener('visibilitychange', () => {
  if (call && document.visibilityState === 'visible') {
    wake(call);
    call.channel.wake();
    const current = call;
    if (!current.voice.starting) current.voice.resume();
    setTimeout(() => recover(current), 700);
    update();
  }
});
