import assert from 'node:assert/strict';
import { test } from 'node:test';
import { fullTitle } from '../../extension/lib/titles.js';

const EPISODE = 'https://www.bilibili.tv/id/play/2432940/31524599';

test('a Bstation episode is named after its series', () => {
  assert.equal(fullTitle(EPISODE, 'E1 - The Battle Begins', 'Black Clover Season 2 E1 - Pertempuran Dimulai - Bstation'),
    'Black Clover Season 2 E1 - The Battle Begins');
});

test('a tab title that belongs to another episode or site is not used', () => {
  const title = 'E1 - The Battle Begins';
  assert.equal(fullTitle(EPISODE, title, 'Black Clover Season 2 E2 - Lain - Bstation'), title);
  assert.equal(fullTitle(EPISODE, title, 'Black Clover Season 2 E12 - Lain - Bstation'), title);
  assert.equal(fullTitle(EPISODE, title, 'Bstation'), title);
  assert.equal(fullTitle(EPISODE, title, undefined), title);
  assert.equal(fullTitle('https://www.youtube.com/watch?v=x', title, 'Foo E1 - Bar'), title);
  assert.equal(fullTitle('https://www.bilibili.tv/id/video/1', 'Trailer', 'Trailer - Bstation'), 'Trailer');
});
