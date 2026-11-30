// Simulates the browser call engine in index.html with a fake mic, fake audio and a fake backend.
// Run:  node demo-ui/tests/call_engine_sim.js
const fs = require('fs'), path = require('path'), vm = require('vm');
const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
let js = html.match(/<script>([\s\S]*)<\/script>/)[1];
js = js.replace('idle>12000', 'idle>600');          // shorten the "nobody spoke" window for the test

let LEVEL = 0, clips = [], texts = [], posts = [], transcripts = [], turnsSeen = [];
const stub = () => new Proxy(function () {}, {
  get: (t, k) => k === 'classList' ? { toggle() {}, add() {}, remove() {} } : k === 'dataset' ? {} : k === 'style' ? {} :
    k === 'getBoundingClientRect' ? () => ({ top: 0, left: 0, width: 0, height: 0 }) :
    k === 'querySelectorAll' ? () => [] : (k === 'hidden' ? false : stub()),
  set: () => true, apply: () => stub(),
});
class FakeAudio {
  constructor(url) { this.url = url; const u = new URL(url); this.lang = u.searchParams.get('lang'); this.text = u.searchParams.get('text'); }
  play() { clips.push(this.lang); texts.push(this.text); this._t = setTimeout(() => this.onended && this.onended(), 300); return Promise.resolve(); }
  pause() { clearTimeout(this._t); }
}
class FakeRecorder {
  constructor() { this.state = 'inactive'; this.mimeType = 'audio/webm'; }
  start() { this.state = 'recording'; }
  stop() { if (this.state === 'inactive') return; this.state = 'inactive'; this.ondataavailable && this.ondataavailable({ data: { size: 5 } }); setTimeout(() => this.onstop && this.onstop(), 0); }
}
const ctx = {
  navigator: { mediaDevices: { getUserMedia: async () => ({ active: true }) } },
  AudioContext: class { resume() { return Promise.resolve(); } createAnalyser() { return { fftSize: 512, getFloatTimeDomainData: b => b.fill(LEVEL) }; } createMediaStreamSource() { return { connect() {}, disconnect() {} }; } },
  MediaRecorder: FakeRecorder, Audio: FakeAudio, FormData, Blob, URL, URLSearchParams, setTimeout, clearTimeout,
  setInterval: (f, ms) => (ms === 2500 ? 0 : setInterval(f, ms)), clearInterval,
  location: { search: '', hostname: 'localhost' }, console,
  document: { querySelector: () => stub(), querySelectorAll: () => [], addEventListener() {} },
  addEventListener() {}, encodeURIComponent,
  fetch: async (url, opt) => {
    const j = o => ({ ok: true, json: async () => o });
    if (url.includes('/voice/transcribe')) return j({ transcript: transcripts.shift() || '' });
    if (url.includes('/sim/turn')) {
      const b = JSON.parse(opt.body); posts.push(b.transcript);
      if (b.transcript === '0') return j({ state: 'COMPLAINT_END', status: 'completed', language: 'te', reply_text: 'complaint registered' });
      if (/telugu/i.test(b.transcript)) return j({ state: 'ASK_NAME', status: 'active', language: 'te', reply_text: 'మీ పేరు ఏమిటి?', slots: {} });
      return j({ state: 'GREETING', status: 'active', language: 'en', reply_text: 'Sorry, I did not catch that.', slots: {} });
    }
    return j({});   // /admin/stats
  },
};
ctx.window = ctx; vm.createContext(ctx);
vm.runInContext(js + '\n;this.__api={R,startCall,key,endCall,GREET}', ctx);
const { R, startCall, key } = ctx.__api;
const sleep = ms => new Promise(r => setTimeout(r, ms));
let ok = 0, bad = 0;
const check = (n, c, x = '') => { c ? ok++ : bad++; console.log((c ? '  ok   ' : '  FAIL ') + n + (c ? '' : ' ' + x)); };

(async () => {
  console.log('\nA. Caller says "Telugu" while the agent is still reading the greeting');
  transcripts.push('Telugu'); LEVEL = 0;
  startCall('worker');
  await sleep(450);                       // agent is part-way through the 2nd (Hindi) clip
  LEVEL = 0.12; await sleep(500); LEVEL = 0;   // caller speaks over it
  await sleep(2400);                      // end-of-speech gap + backend turn + Telugu reply
  console.log('     clips played:', clips.join(' > '));
  const G = ctx.__api.GREET.map(x => x[1]);
  check('greeting stopped: the Telugu and Malayalam greeting clips were never played', !texts.includes(G[2]) && !texts.includes(G[3]), texts.join(' | '));
  check('caller words reached the backend', posts[0] === 'Telugu', JSON.stringify(posts));
  check('agent then spoke in Telugu', clips[clips.length - 1] === 'te' && R.worker.lang === 'te' && R.worker.st === 'ASK_NAME');
  ctx.__api.endCall('worker');

  console.log('\nB. Nobody speaks: agent repeats the language question, then hangs up politely');
  clips = []; texts = []; posts = []; transcripts = []; LEVEL = 0;
  startCall('owner');
  await sleep(6500);
  console.log('     clips played:', clips.join(' > '));
  check('full greeting played once (en hi te ml)', clips.slice(0, 4).join() === 'en,hi,te,ml');
  check('then the short language re-ask was played', clips.length > 4);
  check('call ended by itself after repeated silence', R.owner.on === false);

  console.log('\nC. Worker presses 0 on the keypad mid-call');
  clips = []; posts = []; transcripts = []; LEVEL = 0;
  startCall('worker', false); R.worker.st = 'CONFIRM_APPLY';
  key('worker', '0');
  await sleep(300);
  check('"0" is sent as a complaint (not mapped to "no")', posts[0] === '0', JSON.stringify(posts));
  key('owner', '0');  // owner has no active call: ignored
  console.log(`\n${ok} passed, ${bad} failed`); process.exit(bad ? 1 : 0);
})();
