import {Channel, AudioBus, MicCheck, invite, microphone, stopStream} from './media.js';
import {PhoneVoice} from './voice.js';

const $ = id => document.getElementById(id);
const labels = {
  en: {
    captions:'Captions', original:'Original voice',
    testMic:'Test microphone', stopTest:'Stop test', checking:'Say a few words', detected:'Mic picked up sound',
    quiet:'No sound detected. Check your mic.', missing:'Mic unavailable', volume:'Voice volume',
    testVoice:'Test English voice', replay:'Play again', testError:'Check the media volume and open in Safari or Chrome.',
    restoreMic:'Tap to restart microphone',
    title:'Translated call', audio:'Voice call', cancelJoin:'Cancel', intro:'Speak English. You’ll hear them in English.',
    join:'Join video call', voice:'Join voice call', notice:'This call opens in your browser. A Mac running Kin translates the audio and relays video. Kin saves no recording.',
    allow:'If your phone asks, tap Allow.', about:'About this call',
    name:'You · English', waitShort:'Waiting…', interrupt:'Skip', waiting:'Waiting for them to join', ready:'Connected', otherMuted:'Other mic off', muted:'Mic off',
    share:'Share invite link', copied:'Link copied. Paste it in WhatsApp.', connecting:'Connecting…',
    unclear:'Please say that again', busy:'Please pause a moment', error:'Please repeat that phrase',
    micOn:'Mic on', micOff:'Mic off', camOn:'Camera on', camOff:'Camera off', more:'Sound', hang:'End', left:'Waiting for them to rejoin',
    ended:'Call ended', reconnect:'Connection lost. Join again.', expired:'This link expired. Ask for a new one.',
    denied:'Allow microphone access in Safari or Chrome, then try again.', camera:'Camera unavailable. Voice still works.',
    inUse:'Another app is using the mic. End other calls, then try again.',
    duplicate:'Already open on another device.', restore:'Tap to resume sound',
    weak:'Weak connection', lost:'Reconnecting…', wait:'Please wait. Keep this page open.',
    theirCamera:'Their camera is off', mutedTitle:'Your mic is off', mutedTap:'Tap here to talk',
    them:'They’re speaking', you:'You’re speaking', sheet:'Sound', close:'Done',
    endTitle:'End the call?', stay:'Stay on call', endYes:'End call',
    inApp:'Open this page in Safari or Chrome', micHelp:'How to turn on the mic',
    copyLink:'Copy this link', linkCopied:'Link copied. Paste it in Safari or Chrome.'
  },
  ml: {
    captions:'എഴുത്ത്',
    testMic:'മൈക്ക് പരിശോധിക്കൂ', stopTest:'നിർത്തുക', checking:'ഒന്ന് സംസാരിക്കൂ', detected:'മൈക്കിൽ ശബ്ദം കിട്ടി',
    quiet:'ശബ്ദം കിട്ടിയില്ല. മൈക്ക് നോക്കൂ.', missing:'മൈക്ക് ലഭ്യമല്ല', volume:'ശബ്ദത്തിന്റെ അളവ്',
    testVoice:'മലയാളം ശബ്ദം കേട്ടുനോക്കൂ', replay:'വീണ്ടും കേൾക്കൂ', testError:'ശബ്ദം കൂട്ടി Safari അല്ലെങ്കിൽ Chrome തുറക്കൂ.',
    restoreMic:'മൈക്ക് വീണ്ടും ഓണാക്കൂ',
    title:'ഫോൺ കോൾ', audio:'സംസാരിക്കൂ', cancelJoin:'നിർത്തുക', intro:'മലയാളത്തിൽ സംസാരിക്കൂ. മറുപടിയും മലയാളത്തിൽ കേൾക്കാം.',
    join:'വീഡിയോ കോൾ തുടങ്ങാം', voice:'വിളിക്കാം', notice:'ഈ കോൾ ബ്രൗസറിലാണ്. Kin ഉള്ള ഒരു കമ്പ്യൂട്ടർ ശബ്ദം വിവർത്തനം ചെയ്യുകയും വീഡിയോ കൈമാറുകയും ചെയ്യും. അവർക്ക് നിങ്ങളുടെ ശബ്ദം നേരിട്ട് കേൾക്കാനും കഴിയും. കോൾ റെക്കോർഡ് ചെയ്യില്ല.',
    allow:'ഫോൺ അനുമതി ചോദിച്ചാൽ Allow അമർത്തൂ.', about:'ഈ കോളിനെക്കുറിച്ച്',
    liveNotice:'അവർ നിങ്ങളുടെ ശബ്ദം നേരിട്ട് കേൾക്കുന്നു',
    name:'നിങ്ങൾ · മലയാളം', waitShort:'കാത്തിരിക്കുന്നു', interrupt:'ഒഴിവാക്കൂ', waiting:'അവർ ചേരാൻ കാത്തിരിക്കുന്നു', ready:'കണക്റ്റായി', otherMuted:'അവരുടെ മൈക്ക് ഓഫ്', muted:'മൈക്ക് ഓഫ്',
    connecting:'കണക്റ്റ് ചെയ്യുന്നു…', unclear:'ഒന്നുകൂടി പറയാമോ?', busy:'ഒന്ന് നിൽക്കണേ', error:'വീണ്ടും പറയൂ',
    micOn:'മൈക്ക് ഓൺ', micOff:'മൈക്ക് ഓഫ്', camOn:'ക്യാമറ ഓൺ', camOff:'ക്യാമറ ഓഫ്', more:'ശബ്ദം', hang:'നിർത്തുക', left:'അവർ വീണ്ടും ചേരാൻ കാത്തിരിക്കുന്നു',
    ended:'കോൾ അവസാനിച്ചു', reconnect:'ബന്ധം നഷ്ടപ്പെട്ടു. വീണ്ടും ചേരൂ.', expired:'ഈ ലിങ്ക് ഇനി പ്രവർത്തിക്കില്ല. പുതിയ ലിങ്ക് ചോദിക്കൂ.',
    denied:'Safari അല്ലെങ്കിൽ Chrome തുറന്ന് മൈക്കിന് അനുമതി നൽകൂ.', camera:'ക്യാമറ ലഭ്യമല്ല. സംസാരിക്കാം.',
    inUse:'മറ്റൊരു ആപ്പ് മൈക്ക് ഉപയോഗിക്കുന്നു. ആ കോൾ നിർത്തി വീണ്ടും ശ്രമിക്കൂ.',
    duplicate:'മറ്റൊരു ഫോണിൽ തുറന്നിട്ടുണ്ട്.', restore:'ശബ്ദത്തിനായി ഇവിടെ തൊടൂ',
    weak:'നെറ്റ്‌വർക്ക് കുറവാണ്', lost:'വീണ്ടും കണക്റ്റ് ചെയ്യുന്നു…', wait:'ഒന്ന് കാത്തിരിക്കൂ. ഈ പേജ് അടയ്ക്കരുത്.',
    theirCamera:'അവരുടെ ക്യാമറ ഓഫാണ്', mutedTitle:'നിങ്ങളുടെ മൈക്ക് ഓഫാണ്', mutedTap:'സംസാരിക്കാൻ ഇവിടെ തൊടൂ',
    them:'അവർ സംസാരിക്കുന്നു', you:'നിങ്ങൾ സംസാരിക്കുന്നു', sheet:'കോളിലെ സൗകര്യങ്ങൾ', close:'ശരി',
    endTitle:'കോൾ നിർത്തണോ?', stay:'വേണ്ട, കോൾ തുടരാം', endYes:'അതെ, നിർത്തുക',
    inApp:'ഈ പേജ് Safari-യിലോ Chrome-ലോ തുറക്കൂ', micHelp:'മൈക്ക് ഓണാക്കാൻ',
    copyLink:'ലിങ്ക് കോപ്പി ചെയ്യൂ', linkCopied:'ലിങ്ക് കോപ്പി ആയി. Safari-യിലോ Chrome-ലോ പേസ്റ്റ് ചെയ്യൂ.'
  },
  hi: {
    captions:'कैप्शन',
    testMic:'माइक जाँचें', stopTest:'जाँच रोकें', checking:'कुछ बोलें', detected:'माइक में आवाज़ आई',
    quiet:'आवाज़ नहीं आई। माइक जाँचें।', missing:'माइक उपलब्ध नहीं है', volume:'आवाज़ कम या ज़्यादा करें',
    testVoice:'हिंदी की आवाज़ सुनें', replay:'फिर से सुनें', testError:'आवाज़ बढ़ाएँ और Safari या Chrome खोलें।',
    restoreMic:'माइक फिर चालू करें',
    title:'फ़ोन कॉल', audio:'बात कीजिए', cancelJoin:'रुकें', intro:'हिंदी में बात कीजिए। जवाब भी हिंदी में सुनाई देगा।',
    join:'वीडियो कॉल से जुड़ें', voice:'कॉल से जुड़ें', notice:'यह कॉल ब्राउज़र में होगी। Kin वाला कंप्यूटर आवाज़ का अनुवाद करेगा और वीडियो भेजेगा। वे आपकी असली आवाज़ भी सुन सकते हैं। कॉल रिकॉर्ड नहीं होगी।',
    allow:'फ़ोन पूछे तो Allow दबाएँ।', about:'इस कॉल के बारे में',
    liveNotice:'वे आपकी असली आवाज़ सुन रहे हैं',
    name:'आप · हिंदी', waitShort:'इंतज़ार है', interrupt:'छोड़ें', waiting:'उनके जुड़ने का इंतज़ार है', ready:'जुड़ गए', otherMuted:'उनका माइक बंद है', muted:'माइक बंद है',
    connecting:'जोड़ रहे हैं…', unclear:'फिर से कहेंगे?', busy:'थोड़ा रुकें', error:'फिर से कहेंगे?',
    micOn:'माइक चालू', micOff:'माइक बंद', camOn:'कैमरा चालू', camOff:'कैमरा बंद', more:'आवाज़', hang:'काटें', left:'उनके फिर जुड़ने का इंतज़ार है',
    ended:'कॉल खत्म हुई', reconnect:'संपर्क टूट गया। फिर जुड़ें।', expired:'यह लिंक अब नहीं चलेगा। नया लिंक माँगें।',
    denied:'Safari या Chrome में माइक्रोफ़ोन इस्तेमाल करने की अनुमति दें।', camera:'कैमरा उपलब्ध नहीं है। आवाज़ चालू है।',
    inUse:'कोई दूसरा ऐप माइक इस्तेमाल कर रहा है। वह कॉल बंद करके फिर कोशिश करें।',
    duplicate:'दूसरे फ़ोन पर पहले से खुला है।', restore:'आवाज़ के लिए यहाँ दबाएँ',
    weak:'नेटवर्क कमज़ोर है', lost:'फिर से जोड़ रहे हैं…', wait:'कृपया रुकें। यह पेज बंद न करें।',
    theirCamera:'उनका कैमरा बंद है', mutedTitle:'आपका माइक बंद है', mutedTap:'बोलने के लिए यहाँ दबाएँ',
    them:'वे बोल रहे हैं', you:'आप बोल रहे हैं', sheet:'कॉल की सेटिंग', close:'ठीक है',
    endTitle:'कॉल काटें?', stay:'नहीं, बात जारी रखें', endYes:'हाँ, काटें',
    inApp:'यह पेज Safari या Chrome में खोलें', micHelp:'माइक चालू करने के लिए',
    copyLink:'लिंक कॉपी करें', linkCopied:'लिंक कॉपी हो गया। Safari या Chrome में पेस्ट करें।'
  }
};
// Step by step, because the permission switch is in a different place on each phone.
const steps = {
  en: {
    inApp:['Tap the menu button (⋮ or the compass) on this screen.','Choose “Open in browser”.','Or copy the link below and paste it into Safari or Chrome.'],
    ios:['Tap “aA” or the page menu beside the web address.','Open “Website Settings”.','Set Microphone to “Allow”, then join again.'],
    android:['Tap the lock or settings mark beside the web address.','Open “Permissions”.','Turn on Microphone, then join again.'],
    desktop:['Click the mark beside the web address.','Allow Microphone.','Join again.']
  },
  ml: {
    inApp:['ഈ സ്ക്രീനിലെ മെനു ബട്ടൺ (⋮ അല്ലെങ്കിൽ വടക്കുനോക്കി അടയാളം) അമർത്തൂ.','“Open in browser” എടുക്കൂ.','അല്ലെങ്കിൽ താഴെയുള്ള ലിങ്ക് കോപ്പി ചെയ്ത് Safari-യിലോ Chrome-ലോ ഒട്ടിക്കൂ.'],
    ios:['വെബ് വിലാസത്തിന് അടുത്തുള്ള “aA” അല്ലെങ്കിൽ മെനു അമർത്തൂ.','“Website Settings” തുറക്കൂ.','Microphone “Allow” ആക്കി വീണ്ടും ചേരൂ.'],
    android:['വെബ് വിലാസത്തിന് അടുത്തുള്ള പൂട്ട് അടയാളം അമർത്തൂ.','“Permissions” തുറക്കൂ.','Microphone ഓണാക്കി വീണ്ടും ചേരൂ.'],
    desktop:['വെബ് വിലാസത്തിന് അടുത്തുള്ള അടയാളം അമർത്തൂ.','Microphone അനുവദിക്കൂ.','വീണ്ടും ചേരൂ.']
  },
  hi: {
    inApp:['इस स्क्रीन पर मेनू बटन (⋮ या कम्पास का निशान) दबाएँ।','“Open in browser” चुनें।','या नीचे का लिंक कॉपी करके Safari या Chrome में पेस्ट करें।'],
    ios:['वेब पते के पास “aA” या मेनू दबाएँ।','“Website Settings” खोलें।','Microphone को “Allow” करें, फिर जुड़ें।'],
    android:['वेब पते के पास ताले का निशान दबाएँ।','“Permissions” खोलें।','Microphone चालू करें, फिर जुड़ें।'],
    desktop:['वेब पते के पास का निशान दबाएँ।','Microphone की अनुमति दें।','फिर जुड़ें।']
  }
};

let link;
try { link = invite(location.href); } catch {}
const lang = link?.role === 'guest' ? link.lang : 'en';
const t = labels[lang];
document.documentElement.lang = lang;
document.title = 'Kin · ' + t.title;
$('greeting').textContent = link?.lang === 'hi' ? 'नमस्ते' : 'നമസ്കാരം';
const put = (id, text) => { ($(id).querySelector('span') || $(id)).textContent = text; };
for (const key of ['title','intro','join','voice','cancelJoin','notice','allow','share','restore','interrupt','replay','testVoice','copyLink','stay','endYes','endTitle']) put(key, t[key] || '');
$('aboutTitle').textContent = t.about;
$('sheetTitle').textContent = t.sheet;
$('volumeLabel').textContent = t.volume;
$('sheetClose').textContent = t.close;
for (const [id, title, text] of [['lostNote',t.lost,t.wait], ['mutedNote',t.mutedTitle,t.mutedTap]]) {
  $(id).querySelector('b').textContent = title;
  $(id).querySelector('span').textContent = text;
}
$('language').textContent = t.name;
put('hang', t.hang);
put('cc', t.captions);
put('more', t.more);
if (!link) {
  $('intro').textContent = 'Open the full invitation link to join.';
  for (const id of ['join', 'voice', 'allow', 'about']) $(id).hidden = true;
}
// WhatsApp and other apps open links in a small browser that often cannot use the microphone.
const agent = navigator.userAgent;
const ios = /iPhone|iPad|iPod/.test(agent) || navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1;
const inApp = /WhatsApp|FBAN|FBAV|Instagram|Line\/|; wv\)/.test(agent) ||
  /iPhone|iPad|iPod/.test(agent) && !/Safari\//.test(agent);
function showHelp(kind) {
  $('help').hidden = !kind;
  if (!kind) return;
  $('helpTitle').textContent = kind === 'inApp' ? t.inApp : t.micHelp;
  $('helpSteps').replaceChildren(...steps[lang][kind].map(text =>
    Object.assign(document.createElement('li'), {textContent:text})));
  $('copyLink').hidden = kind !== 'inApp';
}
$('copyLink').onclick = async () => {
  try {
    await navigator.clipboard.writeText(location.href);
    $('helpStatus').textContent = t.linkCopied;
  } catch {
    $('helpLink').hidden = false;
    $('helpLink').value = location.href;
    $('helpLink').select();
  }
};
const permissionHelp = () => showHelp(inApp || !navigator.mediaDevices ? 'inApp' : ios ? 'ios' : /Android/.test(agent) ? 'android' : 'desktop');
if (link && (inApp || !navigator.mediaDevices)) showHelp('inApp');
// Problems are red. "Connecting" and "Call ended" are not problems.
function message(text, calm = false) {
  $('error').textContent = text;
  $('error').classList.toggle('calm', calm);
}

let call;
const english = link?.role === 'me';
if (link && !english) {
  document.body.classList.add('guest');
  $('join').hidden = true;
  $('guestOptions').append($('cc'), $('cam'));
  $('guestOptions').hidden = false;
  // Keep local tests available without crowding the invitation.
  $('about').append(document.querySelector('.audioChecks'), $('micResult'));
}
// Every call starts without captions. They appear only if switched on.
function setCaptions(on) {
  call.captions = on;
  $('cc').setAttribute('aria-pressed',String(on));
  if (!on) clearCaption();
}
$('cc').onclick = () => setCaptions(!call.captions);
// The other person's own voice makes sense only together with captions.
function setListening(original) {
  $('liveVoice').checked = original;
  call.original = original;
  call.liveOutput = false;
  call.voice.clear();
  // Go back to the caller's own choice of captions afterwards.
  if (original) call.chosen = call.captions;
  setCaptions(original || call.chosen);
  clearCaption();
  if (call.joined) call.channel.send(original ? 'original' : 'translated');
  call.voice.enable();
  update();
}
if (english) {
  $('liveChoice').hidden = false;
  $('liveLabel').textContent = t.original;
  $('liveVoice').onchange = () => setListening($('liveVoice').checked);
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
    micTest.bus?.close();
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
  message('');
  setSession('play-and-record');
  const test = micTest = {check:new MicCheck()};
  $('testMic').textContent = t.stopTest;
  $('micResult').textContent = t.checking;
  $('micResult').classList.remove('passed');
  try {
    test.bus = new AudioBus();
    const ready = test.bus.context.resume().catch(() => {});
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
  if (!link || call && $('stage').hidden) return;
  const current = call;
  let voice;
  if (current) {
    voice = current.voice;
  } else {
    stopMicTest();
    stopPreview();
    message('');
    setSession('playback');
    let bus;
    try {
      bus = new AudioBus();
      voice = new PhoneVoice(bus, () => {
        if (voice.blocked && !call) message(t.testError);
      }, () => {},volume.valueAsNumber);
    } catch {
      bus?.close();
      setSession(initialSession);
      return message(t.testError);
    }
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
    else message(t.testError);
  }
}
if (link) {
  $('testMic').hidden = false;
  $('testMic').textContent = t.testMic;
  $('testMic').onclick = testMic;
  $('testVoice').hidden = false;
  $('testVoice').onclick = testSpeaker;
  if (!english) $('liveNotice').textContent = t.liveNotice;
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
  const stage = $('stage');
  if (stage.dataset.link !== call.link) stage.dataset.link = call.link;
  stage.classList.toggle('connected',call.ready && call.link !== 'lost');
  if (!english && call.ready && call.link !== 'lost' && !call.signalled)
    call.signalled = call.voice.signal();
  if (english && $('sheet').open) {
    $('connection').hidden = false;
    const ms = Math.round(call.channel.rtt);
    set('connection', call.link === 'lost' ? t.lost : ms ? 'Round trip to Mac · ' + ms + ' ms' : 'Checking connection…');
  }
  // Rewriting an unchanged status would make screen readers repeat it.
  set('status', call.link === 'lost' ? t.lost : call.ready && call.link === 'weak' ? t.weak
    : !call.ready ? (call.joined ? t.waitShort : t.connecting)
    : call.muted ? t.muted : call.otherMuted ? t.otherMuted : t.ready);
  $('mic').setAttribute('aria-pressed', String(call.muted));
  set('mic', call.muted ? t.micOff : t.micOn);
  $('cam').setAttribute('aria-pressed', String(!call.video));
  set('cam', call.video ? t.camOn : t.camOff);
  $('self').hidden = !call.video;
  $('share').hidden = !call.invite || call.ready;
  $('waiting').hidden = call.ready && !$('remote').hidden;
  set('waitTitle', call.ready ? (english && call.video ? t.theirCamera : t.audio)
    : !call.joined ? t.connecting : call.left ? t.left : t.waiting);
  const live = call.mic?.getAudioTracks()[0];
  const lostMic = !call.muted && !call.recovering && (!live || live.muted || live.readyState !== 'live' ||
    performance.now() - call.lastFrame > 1800);
  $('restore').hidden = call.voice.starting ||
    (!lostMic && !call.voice.blocked && call.audio.context.state === 'running');
  const needMic = lostMic && !call.voice.blocked;
  $('restore').classList.toggle('mic',needMic);
  set('restore', needMic ? t.restoreMic : t.restore);
  const input = call.muted ? 'muted' : lostMic ? 'missing' : call.check.status;
  if (call.input !== input) {
    $('micState').textContent = t[input];
    $('micCheck').dataset.state = input;
    call.input = input;
  }
  $('level').value = call.muted || lostMic ? 0 : call.check.level;
  $('mutedNote').hidden = !call.muted;
  const warn = call.ready && call.link !== 'lost' && $('restore').hidden &&
    (input === 'missing' || input === 'quiet' && english);
  $('micWarn').hidden = !warn;
  set('micWarn', warn ? t[input] : '');
  $('liveNotice').hidden = english || !call.ready || !call.liveListener || call.muted;
  if (call.original && call.ready && !call.liveOutput && call.voice.audible()) {
    call.liveOutput = true;
    call.reportedBlock = false;
    call.channel.send('orendered');
  }
  // Only status codes travel to the Mac dashboard. No test audio or text.
  if (call.channel.joined && call.reported !== input) {
    call.reported = input;
    call.channel.send('i' + input);
  }
  if (call.channel.joined && call.voice.blocked && !call.reportedBlock) {
    call.channel.send('oblocked');
    call.reportedBlock = true;
  } else if (call.channel.joined && !call.voice.blocked && call.reportedBlock) {
    call.channel.send('oidle');
    call.reportedBlock = false;
  }
  $('interrupt').hidden = call.original || !call.voice.active || call.voice.blocked;
  $('replay').hidden = call.original || call.voice.blocked;
  $('replay').disabled = !!call.voice.active;
  set('replay', call.voice.last ? t.replay : t.testVoice);
  const now = performance.now();
  const speaking = !call.muted && now < call.speakingUntil;
  $('mic').classList.toggle('hearing', speaking);
  // Who is talking. Each state is held through the gaps between sentences.
  const theirs = call.ready && call.link !== 'lost' && !call.voice.blocked &&
    (call.original ? call.voice.audible() : !!call.voice.active);
  if (theirs) { call.talker = 'them'; call.talkUntil = now + 1800; }
  else if (speaking && call.ready && (call.talker !== 'them' || now > call.talkUntil)) {
    call.talker = 'you'; call.talkUntil = now + 1800;
  } else if (now > call.talkUntil || !call.ready || call.link === 'lost' || call.muted && call.talker === 'you') call.talker = '';
  const who = call.talker || '';
  $('waitTitle').hidden = call.ready && !english && (call.muted || !$('restore').hidden || who === 'them');
  if (stage.dataset.talker !== who) stage.dataset.talker = who;
  if ($('talking').dataset.who !== who) {
    $('talking').dataset.who = who;
    if (who) set('talking', t[who]);
  }
}
function set(id, text) {
  const el = $(id).querySelector('span') || $(id);
  if (el.textContent !== text) el.textContent = text;
}
// Only problems get a message. Progress would flicker with every sentence.
function hint(text) {
  clearTimeout(call.timer);
  $('hint').textContent = text;
  call.timer = setTimeout(() => { $('hint').textContent = ''; }, 4000);
}
function clearCaption() {
  clearTimeout(call?.captionTimer);
  clearTimeout(call?.pageTimer);
  $('speech').textContent = '';
  $('captions').hidden = true;
}
function showReply(c, reply) {
  if (c !== call) return;
  if (!c.original) {
    c.reportedBlock = false;
    c.channel.send('orendered');
  }
  if (!c.captions || !reply.text) return;
  clearTimeout(c.captionTimer);
  // Follow the voice sentence by sentence and keep at most two lines.
  const said = c.original || reply.whole || reply.shown || c.captionTurn !== reply.turn || !$('speech').textContent
    ? reply.text : c.said + ' ' + reply.text;
  reply.shown = true;
  c.captionTurn = reply.turn;
  const parts = said.match(/[^.!?।]+[.!?।]*\s*/g) || [said];
  while (parts.length > 1 && parts.join('').length > 90) parts.shift();
  // Remember the whole line. The strip may only be showing part of it.
  c.said = parts.join('').trim();
  $('captions').hidden = false;
  const duration = c.original ? Math.max(3500, reply.text.length * 60)
    : 1500 + 1000 * reply.samples.length / 22050;
  page(c, c.said, duration - 1500);
  c.captionTimer = setTimeout(clearCaption, duration);
}
// Two lines at a time, turning over in step with the voice.
function page(c, text, time) {
  clearTimeout(c.pageTimer);
  const speech = $('speech');
  const words = text.split(/\s+/);
  let n = words.length;
  speech.textContent = text;
  while (n > 1 && speech.scrollHeight > speech.clientHeight + 2) speech.textContent = words.slice(0, --n).join(' ');
  if (n === words.length) return;
  const rest = words.slice(n).join(' ');
  const share = speech.textContent.length / text.length;
  c.pageTimer = setTimeout(() => { if (call === c) page(c, rest, time * (1 - share)); }, Math.max(1200, time * share));
}
function finish(reason) {
  const current = call;
  if (!current) return;
  clearCaption();
  for (const id of ['interrupt','replay','restore','mutedNote','micWarn','liveNotice']) $(id).hidden = true;
  for (const id of ['sheet','confirm']) if ($(id).open) $(id).close();
  $('talking').dataset.who = '';
  $('mic').classList.remove('hearing');
  delete $('stage').dataset.link;
  delete $('micCheck').dataset.state;
  call = null;
  clearInterval(current.monitor);
  current.voice?.close();
  clearInterval(current.videoTimer);
  clearTimeout(current.timer);
  clearTimeout(current.timeout);
  current.wake?.release().catch(()=>{});
  current.channel?.close();
  current.audio?.close();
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
  joining(false);
  message(reason, reason === t.ended);
  // An expired link cannot be joined again, so stop offering to.
  if (reason === t.expired)
    for (const id of ['join','voice','allow','testMic','testVoice']) $(id).hidden = true;
  $('lobby').scrollIntoView();
}
function onEvent(e) {
  if (e.type === 'invite' && english) call.invite = e.invite;
  if (e.type === 'joined') {
    clearTimeout(call.timeout);
    call.joined = true;
    // A picture from before a dropped connection may no longer be true.
    clearRemote();
    call.ready = call.liveListener = false;
    call.reported = null;
    call.reportedBlock = false;
    call.invite = e.invite;
    if (call.original) call.channel.send('original');
    if (call.muted) call.channel.send('m');
  }
  if (e.type === 'ready') {
    call.check.reset();
    call.ready = true;
    call.left = false;
    call.voice.endTurn();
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
  if (e.type === 'link') {
    call.link = e.link;
    if (e.link === 'lost') {
      call.liveOutput = false;
      if (call.original) call.voice.clear();
    }
  }
  if (e.type === 'listening') call.liveListener = e.original;
  if (e.type === 'mute') {
    call.otherMuted = e.muted;
    if (e.muted && call.original) call.voice.clear();
  }
  if (e.type === 'video') {
    const old = $('remote').src;
    $('remote').src = URL.createObjectURL(new Blob([e.bytes], {type:'image/jpeg'}));
    $('remote').hidden = false;
    if (old) { URL.revokeObjectURL(old); return; }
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
  if (['busy','unclear','error'].includes(e.type)) hint(t[e.type]);
  update();
}
async function sendFrame(c) {
  const video = $('self'), stream = c.video;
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
    if (frame && frame.size < 64000) {
      const bytes = await frame.arrayBuffer();
      if (call === c && c.video === stream && c.ready && c.link !== 'lost')
        c.channel.send('v',bytes);
    }
  } finally { c.sending = false; }
}
function hideCamera(c) {
  clearInterval(c.videoTimer);
  c.video.getVideoTracks()[0].onended = null;
  stopStream(c.video);
  c.video = null;
  $('self').srcObject = null;
  c.channel.send('c');
  update();
}
async function showCamera(c, video) {
  c.video = video;
  const track = video.getVideoTracks()[0];
  track.onended = () => { if (call === c && c.video === video) hideCamera(c); };
  $('self').srcObject = video;
  $('self').muted = true;
  update();
  try {
    await $('self').play();
    if (call !== c || c.video !== video) return;
    c.videoTimer = setInterval(() => sendFrame(c), 125);
  } catch {
    // Turning the camera off while play() is pending can reject its promise.
    if (call !== c || c.video !== video) return;
    hideCamera(c);
    hint(t.camera);
  }
}
const camera = {facingMode:'user', width:{ideal:640}, height:{ideal:480}, frameRate:{ideal:15}};
async function toggleCamera(c) {
  if (c.video) return hideCamera(c);
  if (c.requesting) return;
  c.requesting = true;
  try {
    const video = await navigator.mediaDevices.getUserMedia({video:camera});
    if (call !== c) return stopStream(video);
    showCamera(c,video);
  } catch {
    if (call === c) hint(t.camera);
  } finally { c.requesting = false; }
}
async function wake(c) {
  if (c.waking || c.wake && !c.wake.released) return;
  c.waking = true;
  try {
    const lock = await navigator.wakeLock.request('screen');
    if (call === c) c.wake = lock;
    else await lock.release();
  } catch {} finally { c.waking = false; }
}
async function attachMic(c, stream) {
  if (call !== c || c.muted) return stopStream(stream);
  stopStream(c.mic);
  c.mic = stream;
  const track = stream.getAudioTracks()[0];
  c.check.reset();
  track.enabled = !c.muted;
  track.onmute = track.onunmute = track.onended = update;
  c.attachedAt = c.lastFrame = performance.now();
  await c.audio.capture(stream, data => {
    if (call !== c || stream !== c.mic) return;
    c.lastFrame = performance.now();
    if (c.muted || track.readyState !== 'live' || track.muted) return;
    if (c.lastFrame - c.attachedAt > 2000) c.triedRecovery = false;
    const samples = new Int16Array(data);
    c.check.feed(samples);
    if (c.check.talking) c.speakingUntil = c.lastFrame + 450;
    if (c.ready) c.channel.send('a',data);
  },c.voice.output);
}
// One automatic attempt after a lost device or stalled worklet. A failed
// attempt leaves a single large retry control instead of repeated prompts.
function monitor(c) {
  if (call !== c) return;
  const track = c.mic?.getAudioTracks()[0];
  if (!document.hidden && !c.muted && !c.recovering && !c.triedRecovery &&
      c.audio.context.state === 'running' && (track?.readyState === 'ended' ||
      !track?.muted && performance.now() - c.lastFrame > 1800)) {
    c.triedRecovery = true;
    recover(c);
  }
  update();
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
    const interrupted = c.audio.context.state !== 'running';
    if (!c.voice.active && (manual || !c.voice.running)) c.voice.resume();
    if (c.audio.context.state !== 'running') {
      await Promise.race([c.audio.context.resume(), new Promise(r => setTimeout(r,700))]);
    }
    const track = c.mic?.getAudioTracks()[0];
    if (c !== call || c.muted) return;
    // A suspended audio clock produces no capture frames. Give a healthy
    // track time to start sending again before requesting the mic anew.
    if (!track || track.readyState !== 'live' || manual && track.muted ||
        !interrupted && !track.muted && performance.now() - c.lastFrame > 1800) {
      c.triedRecovery = true;
      await attachMic(c, await navigator.mediaDevices.getUserMedia(microphone));
    }
  } catch { if (manual && call === c) hint(t.denied); }
  finally { c.recovering = false; update(); }
}
function joining(pending) {
  $('cancelJoin').hidden = !pending;
  $('voice').hidden = pending;
  $('join').hidden = pending || !english;
  $('about').hidden = pending;
  for (const id of ['testMic','testVoice']) $(id).hidden = pending;
}
async function start(video) {
  if (call || !link || $('voice').hidden) return;
  autoJoin = false;
  joining(true);
  message(t.connecting, true);
  showHelp('');
  stopMicTest();
  stopPreview();
  setSession('play-and-record');
  const c = call = {check:new MicCheck(), muted:false, ready:false,
    speakingUntil:0, link:'good', original:false, captions:false};
  try {
    c.audio = new AudioBus();
    c.voice = new PhoneVoice(c.audio, update, reply => showReply(c,reply), volume.valueAsNumber,
      () => !c.muted && performance.now() < c.speakingUntil);
    c.channel = new Channel(location.href, e => { if (call === c) onEvent(e); },
      code => { if (call === c) finish(code === 4001 ? t.duplicate : [4000,4003].includes(code) ? t.expired : t.reconnect); }, true);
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
    $('liveVoice').checked = false;
    setCaptions(false);
    c.audio.context.onstatechange = () => {
      if (call !== c) return;
      if (c.audio.context.state === 'running') c.lastFrame = performance.now();
      else if (!c.voice.starting) return c.voice.pause();
      update();
    };
    c.voice.enable();
    c.monitor = setInterval(() => monitor(c), 250);
    update();
    c.timeout = setTimeout(() => { if (call === c) finish(t.reconnect); }, 16000);
    await c.channel.open();
    if (call !== c) return;
    wake(c);
    if (c.video) showCamera(c, c.video);
    else if (video) hint(t.camera);
  } catch (err) {
    const device = ['NotAllowedError','NotFoundError','NotReadableError','OverconstrainedError','SecurityError'].includes(err?.name);
    if (call !== c) return;
    const busy = err?.name === 'NotReadableError';
    const unsupported = !c.voice || !c.audio.context.audioWorklet;
    const problem = busy ? t.inUse : device || !navigator.mediaDevices ? t.denied : t.reconnect;
    finish(unsupported ? t.testError : problem);
    if (!busy && (device || !navigator.mediaDevices)) permissionHelp();
  }
}
$('cancelJoin').onclick = () => finish(t.ended);
$('join').onclick = () => start(true);
$('voice').onclick = () => start(false);
// Ending takes two deliberate taps, so a brush against the screen cannot do it.
$('hang').onclick = () => $('confirm').showModal();
$('stay').onclick = () => $('confirm').close();
$('endYes').onclick = () => finish(t.ended);
$('more').onclick = () => $('sheet').showModal();
$('sheetClose').onclick = () => $('sheet').close();
// A tap outside a sheet closes it.
for (const id of ['sheet','confirm']) $(id).onclick = e => { if (e.target === $(id)) $(id).close(); };
$('interrupt').onclick = () => {
  call.voice.skip();
  if (!call.voice.active) clearCaption();
};
$('mutedNote').onclick = () => { if (call.muted) $('mic').click(); };
$('mic').onclick = () => {
  call.muted = !call.muted;
  call.check.reset();

  const track = call.mic?.getAudioTracks()[0];
  if (track) track.enabled = !call.muted;
  if (!call.muted && (!track || track.readyState !== 'live' || track.muted)) recover(call,true);
  call.channel.send(call.muted ? 'm' : 'u');
  update();
};
$('cam').onclick = () => toggleCamera(call);
$('restore').onclick = () => recover(call,true);
$('replay').onclick = () => {
  $('sheet').close();
  if (call.voice.last) call.voice.replay();
  else testSpeaker();
};
$('share').onclick = async () => {
  const c = call, url = c.invite;
  try {
    if (navigator.share) await navigator.share({title:'Kin', url});
    else {
      await navigator.clipboard.writeText(url);
      if (call === c) $('shareStatus').textContent = t.copied;
    }
  } catch (e) {
    if (e.name === 'AbortError' || call !== c) return;
    $('copyBox').hidden = false;
    $('copyBox').value = url;
    $('copyBox').select();
  }
};
// A visible invitation asks only for the mic. Never auto-rejoin after
// hanging up or returning to a page restored from the back-forward cache.
let autoJoin = link && !english && !inApp && navigator.mediaDevices;
function openInvitation() {
  if (!autoJoin || document.hidden) return;
  autoJoin = false;
  start(false);
}
openInvitation();
$('stage').addEventListener('click', e => {
  if (call?.voice.blocked && !e.target.closest('button,dialog')) recover(call,true);
});
function leavePage() {
  autoJoin = false;
  stopMicTest();
  stopPreview();
  finish(t.ended);
}
addEventListener('pagehide', leavePage);
// Both roles use /call. Following a different invitation in the same tab
// otherwise only changes the hash, leaving the old mic and language active.
addEventListener('hashchange', () => {
  leavePage();
  location.reload();
});
addEventListener('online', () => call?.channel.wake());
document.addEventListener('visibilitychange', () => {
  if (autoJoin) return openInvitation();
  if (call?.mic && document.visibilityState === 'visible') {
    wake(call);
    call.channel.wake();
    const current = call;
    if (!current.voice.starting) current.voice.resume();
    setTimeout(() => recover(current), 700);
    update();
  }
});
