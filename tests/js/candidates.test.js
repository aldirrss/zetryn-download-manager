import assert from 'node:assert/strict';
import { test } from 'node:test';
import { addRequest, classify, markStale, needsChoice, rankCandidates } from '../../extension/lib/candidates.js';

let clock = 0;
const seen = (url, contentType = '', extra = {}) => ({ url, contentType, size: 0, time: (clock += 100), ...extra });
const urls = (requests) => rankCandidates(requests).map((c) => c.url);

test('playlists are recognised by address or by type', () => {
  assert.equal(classify(seen('https://a.example/x.m3u8?token=1.mp4')), 'hls');
  assert.equal(classify(seen('https://a.example/play?id=1', 'application/vnd.apple.mpegurl; charset=utf-8')), 'hls');
  assert.equal(classify(seen('https://a.example/play', 'application/x-mpegURL')), 'hls');
  assert.equal(classify(seen('https://a.example/x.mpd')), 'dash');
  assert.equal(classify(seen('https://a.example/x', 'application/dash+xml')), 'dash');
});

test('direct files are recognised, segments and pages are not', () => {
  assert.equal(classify(seen('https://a.example/x.mp4?sig=a')), 'file');
  assert.equal(classify(seen('https://a.example/get', 'video/webm')), 'file');
  assert.equal(classify(seen('https://a.example/movie.ts', 'video/mp2t')), 'file');
  assert.equal(classify(seen('https://a.example/chunk.m4s', 'video/mp4')), null);
  assert.equal(classify(seen('https://a.example/app.ts', 'text/javascript')), null);
  assert.equal(classify(seen('https://a.example/x.m3u8', 'text/html')), null);
  assert.equal(classify(seen('blob:https://a.example/1', 'video/mp4')), null);
  assert.equal(classify(seen('https://a.example/', 'text/html')), null);
});

test('master playlist ranks above variants, and variants above files', () => {
  assert.deepEqual(urls([
    seen('https://a.example/teaser.mp4'), seen('https://a.example/v/abc.m3u8'), seen('https://a.example/v/720/index.m3u8'),
  ]), ['https://a.example/v/abc.m3u8', 'https://a.example/v/720/index.m3u8', 'https://a.example/teaser.mp4']);
  assert.equal(urls([seen('https://a.example/v/720.m3u8'), seen('https://a.example/v/master.m3u8')])[0], 'https://a.example/v/master.m3u8');
});

test('numbered segments are never offered one by one', () => {
  const ts = [1, 2, 3].map((n) => seen(`https://a.example/seg-${n}.ts`, 'video/mp2t'));
  assert.deepEqual(urls(ts), []);
  const mp4 = [1, 2, 3].map((n) => seen(`https://a.example/v/part${n}.mp4?x=${n}`, 'video/mp4'));
  assert.deepEqual(urls(mp4), []);
  const playlist = seen('https://a.example/index.m3u8');
  assert.deepEqual(urls([playlist, ts[0]]), [playlist.url]);
});

test('a standalone .ts video is offered', () => {
  assert.deepEqual(urls([seen('https://a.example/recording.ts', 'video/mp2t')]), ['https://a.example/recording.ts']);
});

test('two separate files stay two candidates, the larger first', () => {
  assert.deepEqual(urls([
    seen('https://a.example/video1.mp4', 'video/mp4', { size: 10 }), seen('https://a.example/video2.mp4', 'video/mp4', { size: 90 }),
  ]), ['https://a.example/video2.mp4', 'https://a.example/video1.mp4']);
});

test('advertising is ignored', () => {
  assert.deepEqual(urls([seen('https://ad.doubleclick.net/x.mp4'), seen('https://imasdk.googleapis.com/a.m3u8')]), []);
});

test('repeated range requests count once and memory is bounded', () => {
  let list = [];
  for (let i = 0; i < 5; i += 1) list = addRequest(list, seen('https://a.example/x.mp4', 'video/mp4', { size: i }));
  assert.equal(list.length, 1);
  assert.equal(list[0].size, 4);
  for (let i = 0; i < 500; i += 1) list = addRequest(list, seen(`https://a.example/s${i}.ts`, 'video/mp2t'));
  assert.ok(list.length <= 60);
  assert.ok(list.some((r) => r.url.endsWith('x.mp4')), 'segments must not push out real videos');
});

test('streams from before an in-page navigation rank last', () => {
  const old = markStale([seen('https://a.example/old/master.m3u8')], clock + 10_000);
  const fresh = seen('https://a.example/new/x.m3u8');
  assert.deepEqual(urls([...old, fresh]), [fresh.url, 'https://a.example/old/master.m3u8']);
  assert.equal(markStale([seen('https://a.example/just.m3u8')], clock + 100)[0].stale, undefined);
});

test('the address the clicked video plays from comes first and is never dropped', () => {
  const clips = [1, 2, 3].map((n) => seen(`https://a.example/clip${n}.mp4`, 'video/mp4', { size: n }));
  assert.equal(rankCandidates(clips, clips[0].url)[0].url, clips[0].url);
  assert.equal(rankCandidates([], 'https://a.example/x?id=1')[0].url, 'https://a.example/x?id=1');
  assert.deepEqual(rankCandidates([], 'blob:https://a.example/1'), []);
});

test('unrelated streams need a choice, variants of one stream do not', () => {
  const one = [seen('https://a.example/v1/master.m3u8'), seen('https://a.example/v1/720/index.m3u8')];
  assert.equal(needsChoice(rankCandidates(one)), false);
  const later = seen('https://a.example/v2/master.m3u8', '', { time: clock += 9000 });
  assert.equal(needsChoice(rankCandidates([...one, later])), true);
  assert.equal(needsChoice(rankCandidates([...markStale(one, clock + 9000), later])), false);
  const files = [seen('https://a.example/a.mp4'), seen('https://a.example/b.mp4')];
  assert.equal(needsChoice(rankCandidates(files)), true);
  assert.equal(needsChoice(rankCandidates(files, files[0].url)), false);
});

test('variants on another subdomain belong to their master, streams of other sites do not', () => {
  const at = (url, time) => seen(url, 'application/vnd.apple.mpegurl', { time });
  const master = at('https://stream.mux.com/abc.m3u8', 1000);
  assert.equal(needsChoice(rankCandidates([master, at('https://manifest-x.fastly.mux.com/q/rendition.m3u8', 1900)])), false);
  assert.equal(needsChoice(rankCandidates([master, at('https://ads.example/rendition.m3u8', 1900)])), true);
  assert.equal(needsChoice(rankCandidates([at('https://a.co.id/1.m3u8', 1000), at('https://b.co.id/2.m3u8', 1900)])), true);
  assert.equal(needsChoice(rankCandidates([at('https://10.0.0.1/1.m3u8', 1000), at('https://20.1.0.1/2.m3u8', 1900)])), true);
});
