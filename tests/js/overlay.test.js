import assert from 'node:assert/strict';
import { test } from 'node:test';
import '../../extension/content/overlay.js';

const { addedLabel, durationLabel, qualityTag, sizeLabel } = globalThis.ZDM;

test('the menu tells whether a download was added or still needs an answer', () => {
  assert.equal(addedLabel({ job_id: 'j', existing: false }), '✓ Added to downloads');
  assert.equal(addedLabel({ job_id: 'j', existing: true }), 'Already in ZDM');
  assert.equal(addedLabel({ job_id: '', existing: false, asking: true }), 'Continue in the ZDM window');
  assert.equal(addedLabel(undefined), '✓ Added to downloads');
});

test('labels in the menu', () => {
  assert.deepEqual([0, 600_000, 13_000_000, 3_000_000_000].map(sizeLabel), ['', '0.6 MB', '12 MB', '2.8 GB']);
  assert.deepEqual([18.4, 75, 3725, NaN, Infinity, 0].map(durationLabel), ['0:18', '1:15', '1:02:05', '', '', '']);
  assert.deepEqual([4320, 2160, 1440, 1080, 720, 480].map(qualityTag), ['8K', '4K', '2K', 'HD', 'HD', '']);
});
