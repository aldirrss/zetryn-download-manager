import assert from 'node:assert/strict';
import { test } from 'node:test';
import { loginSiteFor, normaliseSite, toNetscape } from '../../extension/lib/cookies.js';

test('login is used only for enabled sites and their subdomains', () => {
  assert.equal(loginSiteFor('https://www.tiktok.com/x', ['tiktok.com']), 'tiktok.com');
  assert.equal(loginSiteFor('https://tiktok.com/x', ['tiktok.com']), 'tiktok.com');
  assert.equal(loginSiteFor('https://nottiktok.com/x', ['tiktok.com']), null);
  assert.equal(loginSiteFor('https://www.tiktok.com/x', []), null);
  assert.equal(loginSiteFor('about:blank', ['tiktok.com']), null);
});

test('typed sites are reduced to a host, and nonsense is refused', () => {
  assert.equal(normaliseSite(' https://www.Bilibili.tv/id/play '), 'bilibili.tv');
  assert.equal(normaliseSite('youtube.com'), 'youtube.com');
  for (const bad of ['', 'com', 'a b', 'localhost', 'javascript:alert(1)']) assert.equal(normaliseSite(bad), null, bad);
});

test('cookies become a Netscape file and cannot add lines of their own', () => {
  const text = toNetscape([
    { domain: '.a.example', hostOnly: false, path: '/', secure: true, httpOnly: true, expirationDate: 99.5, name: 'sid', value: 'v1' },
    { domain: 'a.example', hostOnly: true, path: '/x', secure: false, httpOnly: false, name: 'b', value: '' },
    { domain: 'a.example', hostOnly: true, path: '/', secure: false, httpOnly: false, name: 'evil', value: 'x\n.b.example\tTRUE' },
  ]);
  assert.deepEqual(text.split('\n'), ['# Netscape HTTP Cookie File',
    '#HttpOnly_.a.example\tTRUE\t/\tTRUE\t99\tsid\tv1', 'a.example\tFALSE\t/x\tFALSE\t0\tb\t', '']);
});
