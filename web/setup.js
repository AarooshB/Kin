import {AudioBus, Channel, stopStream, microphone} from './media.js';
const $ = id => document.getElementById(id);
const pick = () => document.querySelector('[name=language]:checked').value;
let state, bridge, poll;
function languages(lang) {
  $('namaste').lang = lang;
  $('namaste').textContent = lang === 'ml' ? 'നമസ്കാരം' : 'नमस्ते';
  const language = lang === 'ml' ? 'Malayalam' : 'Hindi';
  $('herLanguage').textContent = language;
  $('familyState').textContent = 'Grandma · ' + language;
  $('copy').textContent = 'Copy ' + language + ' invitation';
  localStorage.setItem('language', lang);
}
function soundStatus(check, present) {
  if (!present) return 'Waiting to join';
  if (!check) return 'Connected';
  const mic = {checking:'Say a few words',quiet:'No sound detected yet',missing:'Check mic access',
    muted:'Mic off',detected:check.speech ? 'Speech received' : 'Mic picked up sound'};
  const speaker = {blocked:'Tap to resume sound on this device',sent:'Translation sent',rendered:'Voice reached output'};
  return [mic[check.input],speaker[check.output]].filter(Boolean).join(' · ');
}
function present(data) {
  if (data.pending) {
    const seconds = data.waitingSeconds || 0;
    $('linkStatus').textContent = data.alternate ? 'Checking your link…' :
      seconds < 15 ? 'Preparing your shareable links…' : 'Waiting for Cloudflare…';
    $('elapsed').textContent = Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2,'0');
  }
  if (data.mode === 'phones') for (const who of ['me','family']) {
      const connected = data.peers.includes(who);
      $(who + 'State').classList.toggle('connected', connected);
      $(who + 'Check').textContent = soundStatus(data.sound?.[who],connected);
      if (who === 'me') $('own').hidden = connected;
    }
  if (state && data.mode === state.mode && data.own === state.own &&
      data.family === state.family &&
      data.pending === state.pending && data.published === state.published && data.error === state.error) return;
  if (bridge && data.mode !== 'bridge') disconnect();
  state = data;
  for (const id of ['form','phones','bridge']) $(id).hidden = id !== (data.mode || 'form');
  $('stop').hidden = !data.mode;
  $('progress').textContent = data.error || '';
  if (data.language) languages(data.language);
  if (data.mode === 'phones') {
    $('qr').hidden = $('shareLinks').hidden = !data.family;
    $('preparing').hidden = !data.pending;
    $('retry').hidden = data.pending || !!data.family;
    $('alternateOption').hidden = $('retry').hidden;
    if (data.qr) $('qr').src = data.qr;
    else $('qr').removeAttribute('src');
    $('own').href = data.own;
    $('copied').textContent = '';
    $('manual').hidden = true;
  } else {
    $('qr').removeAttribute('src');
    $('own').removeAttribute('href');
    $('manual').value = '';
  }
  if (data.mode === 'bridge') $('stop').textContent = 'Stop and return';
  else $('stop').textContent = 'End session and disable links';
  clearInterval(poll);
  poll = setInterval(() => control('state'), data.pending ? 1000 : 3000);
}
async function request(action, mode) {
  const response = await fetch('/control', {method:'POST', headers:{'Content-Type':'application/json','X-Call':'local'},
    body:JSON.stringify({action, mode, language:pick(), links:true})});
  if (!response.ok) throw Error();
  return response.json();
}
let busy = false;
async function control(action, mode) {
  if (busy) return;
  busy = true;
  if (action === 'start') $('progress').textContent = mode === 'phones' ? 'Opening your call…' : '';
  if (action !== 'state') $('create').disabled = $('desktop').disabled = $('retry').disabled = $('alternate').disabled = true;
  try {
    // Another tab may have started a room. Avoid replacing its pending URL.
    if (action === 'start') {
      const current = await request('state');
      if (current.mode) return present(current);
    }
    present(await request(action,mode));
  } catch { $('progress').textContent = 'Check that Kin is running on this Mac, then reload.'; }
  finally {
    $('create').disabled = $('desktop').disabled = $('retry').disabled = $('alternate').disabled = false;
    busy = false;
  }
}
async function copyInvite(role) {
  const invitation = state?.[role];
  if (!invitation || !state.published) return;
  const label = role === 'me' ? 'English' : state.language === 'ml' ? 'Malayalam' : 'Hindi';
  $('manual').hidden = true;
  try {
    await navigator.clipboard.writeText(invitation);
    $('copied').textContent = label + ' link copied. ' +
      (role === 'me' ? 'Keep this link for yourself.' : 'Paste it in WhatsApp.');
  } catch {
    $('manual').hidden = false;
    $('manual').value = invitation;
    $('manual').setAttribute('aria-label',label + ' invitation');
    $('manual').select();
    $('copied').textContent = 'Copy the selected ' + label + ' link.';
  }
}
$('copy').onclick = () => copyInvite('family');
$('copyEnglish').onclick = () => copyInvite('me');
function disconnect(reason = '') {
  const b = bridge;
  bridge = null;
  if (b) {
    b.me?.close(); b.family?.close();
    b.local?.close(); b.virtual?.close();
    stopStream(b.tab); stopStream(b.mic);
  }
  $('live').hidden = true;
  $('bridge').classList.remove('connected');
  $('connect').hidden = false;
  $('mine').textContent = '';
  $('theirs').textContent = 'Listening for Grandma…';
  $('progress').textContent = reason;
}
$('connect').onclick = async () => {
  if (bridge) return;
  const b = bridge = {};
  $('progress').textContent = 'Waiting for audio permissions…';
  const lost = () => { if (bridge === b) disconnect('Audio disconnected. Reconnect the tab.'); };
  try {
    if (!AudioContext.prototype.setSinkId || !navigator.mediaDevices?.getDisplayMedia)
      throw Error('Use a recent version of Chrome on this Mac.');
    b.local = new AudioBus();
    b.virtual = new AudioBus();
    const tab = await navigator.mediaDevices.getDisplayMedia({video:true, audio:{suppressLocalAudioPlayback:true},
      selfBrowserSurface:'exclude', systemAudio:'exclude', surfaceSwitching:'exclude'});
    if (bridge !== b) return stopStream(tab);
    b.tab = tab;
    const track = tab.getAudioTracks()[0];
    if (!track || tab.getVideoTracks()[0]?.getSettings().displaySurface !== 'browser')
      throw Error('Choose the WhatsApp tab and switch on Share tab audio.');
    for (const t of tab.getTracks()) t.onended = lost;
    const mic = await navigator.mediaDevices.getUserMedia(microphone);
    if (bridge !== b) return stopStream(mic);
    b.mic = mic;
    const devices = await navigator.mediaDevices.enumerateDevices();
    const sink = devices.find(d => d.kind === 'audiooutput' && d.deviceId !== 'default' && /BlackHole 2ch/i.test(d.label));
    if (!sink) throw Error('Install BlackHole 2ch and reopen Chrome.');
    if (/BlackHole/i.test(mic.getAudioTracks()[0].label) ||
        devices.some(d => d.kind === 'audiooutput' && d.deviceId === 'default' && /BlackHole/i.test(d.label)))
      throw Error('Set the Mac’s default input and output to physical devices.');
    mic.getAudioTracks()[0].onended = lost;
    await b.virtual.context.setSinkId(sink.deviceId);
    b.virtual.context.onsinkchange = () => { if (b.virtual.context.sinkId !== sink.deviceId) lost(); };
    await Promise.all([b.local.context.resume(), b.virtual.context.resume()]);
    if (bridge !== b) return;
    function receive(e, local) {
      if (bridge !== b) return;
      if (e.type === 'sound') (local ? b.local : b.virtual).play(e.samples);
      if (e.type === 'sound' && local) $('theirs').textContent = e.text;
      if (local && e.type === 'working') $('mine').textContent = 'Translating your voice…';
      if (local && e.type === 'sent') $('mine').textContent = 'Sent to Grandma';
      if (local && e.type === 'busy') $('mine').textContent = 'Pause a moment, then try again.';
      if (e.type === 'ready') {
        b.ready = true;
        $('progress').textContent = '';
        $('bridge').classList.add('connected');
        $('live').hidden = false;
        $('connect').hidden = true;
      }
      if (e.type === 'unclear' || e.type === 'error') $(local ? 'mine' : 'theirs').textContent = 'Couldn’t translate. Please repeat.';
      if (e.type === 'left') lost();
    }
    b.me = new Channel(state.me, e => receive(e, true), lost);
    b.family = new Channel(state.family, e => receive(e, false), lost);
    await Promise.all([
      b.local.capture(mic, data => { if (b.ready) b.me.send('a',data); }),
      b.virtual.capture(new MediaStream([track]), data => { if (b.ready) b.family.send('a',data); })
    ]);
    if (bridge === b) await Promise.all([b.me.open(), b.family.open()]);
  } catch (err) { if (bridge === b) disconnect(err.message || 'Check microphone and tab access.'); }
};
$('stop').onclick = () => { disconnect(); control('stop'); };
$('create').onclick = () => control('start','phones');
$('retry').onclick = () => control('retry');
$('alternate').onclick = () => control('alternate');
$('desktop').onclick = () => control('start','bridge');
if (localStorage.getItem('language') === 'hi') document.querySelector('[value=hi]').checked = true;
for (const el of document.querySelectorAll('input[type=radio]')) el.onchange = () => languages(pick());
languages(pick());
window.addEventListener('pagehide', () => disconnect());
control('state');
