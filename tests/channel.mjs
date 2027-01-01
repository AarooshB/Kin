import assert from 'node:assert/strict';
import test from 'node:test';
import {Channel} from '../web/media.js';

function channel(t) {
  const c = new Channel('https://example.invalid', () => {}, () => {}, true);
  t.after(() => c.close());
  return c;
}

test('retry transient failures even on first join, stop on expired invitation', t => {
  const c = channel(t);
  c.dropped(1006);
  assert.equal(c.link,'lost');
  assert.ok(c.retry);
  c.dropped(4003);
  assert.ok(c.closed);
});

test('a retry buffers audio immediately and discards it on mute and hang-up', t => {
  const c = channel(t);
  c.member = c.joined = true;
  let code;
  c.ws = {close(value){code=value;}};
  c.abandon();
  assert.equal(code,4002);
  for (let i=0; i<120; ++i) c.send('a',i);
  assert.equal(c.held.length,100);
  assert.equal(c.held[0].data,20);
  c.send('m');
  c.send('u');
  assert.equal(c.held.length,0);
  c.send('a',121);
  c.close();
  assert.equal(c.held.length,0);
});

test('only a resumed call picks up recent audio, never old audio', async t => {
  for (const resumed of [false,true]) {
    const c = channel(t);
    c.member = true;
    c.language = 'en';
    c.send('a','too old');
    c.held[0].at -= 6100;
    c.send('a','recent');
    const sent = [];
    c.send = (kind,data) => sent.push([kind,data]);
    c.ws = {close(){}};
    c.challenge = new Uint8Array(24);
    c.key = await crypto.subtle.generateKey({name:'AES-GCM',length:256},false,['encrypt','decrypt']);
    const bytes = new TextEncoder().encode('j'+JSON.stringify({type:'joined',language:'en',resumed}));
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const additionalData = Uint8Array.of(...new TextEncoder().encode('out'),...c.challenge);
    const message = await crypto.subtle.encrypt({name:'AES-GCM',iv,additionalData},c.key,bytes);
    await c.receive(Uint8Array.of(...iv,...new Uint8Array(message)).buffer,c.ws);
    assert.deepEqual(sent,resumed ? [['a','recent']] : []);
    assert.equal(c.held.length,0);
  }
});
