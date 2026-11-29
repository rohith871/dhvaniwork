/**
 * DhvaniWork — Bhasha-Tech Real Voice-First Call Engine
 * Connected to FastAPI backend with Groq NLU and Edge-TTS synthesis.
 */

const API_BASE = 'http://localhost:8000';

// State Machine Steps for Steppers
const WORKER_STATES = [
  'GREETING',
  'ASK_NAME',
  'ASK_SKILL',
  'ASK_STATE',
  'ASK_DISTRICT',
  'ASK_AREA',
  'ASK_DATE',
  'ASK_TIME',
  'ASK_WAGE',
  'SELECT_JOB',
  'CONFIRM_APPLY',
  'APPLIED_END'
];

const OWNER_STATES = [
  'GREETING',
  'ASK_WORK_TYPE',
  'ASK_SEATS_TOTAL',
  'ASK_STATE',
  'ASK_DISTRICT',
  'ASK_AREA',
  'ASK_DATE',
  'ASK_TIME',
  'ASK_WAGE',
  'ASK_FOOD',
  'ASK_TRANSPORT',
  'CONFIRM_JOB',
  'POSTED_END'
];

// Contextual Quick Reply Suggestions
const QUICK_SUGGESTIONS = {
  worker: {
    'GREETING': ['English', 'Hindi', 'Telugu', 'Malayalam'],
    'ASK_NAME': ['Ramesh Kumar', 'Suresh Patel', 'Koya Rohith'],
    'ASK_SKILL': ['Construction', 'Loading', 'Painting', 'Helper'],
    'ASK_STATE': ['Kerala', 'Telangana', 'West Bengal'],
    'ASK_DISTRICT': ['Ernakulam', 'Kollam', 'Kozhikode'],
    'ASK_AREA': ['Aluva', 'Kochi', 'Edappally'],
    'ASK_DATE': ['Today', 'Tomorrow', '2026-11-30'],
    'ASK_TIME': ['08:00 AM', '09:00 AM'],
    'ASK_WAGE': ['850', '900', '1000'],
    'SELECT_JOB': ['1', '2', '3'],
    'CONFIRM_APPLY': ['Yes', 'No'],
    'APPLIED_END': ['Call Again / End']
  },
  owner: {
    'GREETING': ['English', 'Hindi', 'Malayalam'],
    'ASK_WORK_TYPE': ['Masonry Construction', 'Warehouse Loading', 'Interior Painting'],
    'ASK_SEATS_TOTAL': ['3', '4', '6'],
    'ASK_STATE': ['Kerala', 'Telangana'],
    'ASK_DISTRICT': ['Ernakulam', 'Hyderabad'],
    'ASK_AREA': ['Aluva', 'Kochi Port', 'Gachibowli'],
    'ASK_DATE': ['Today', 'Tomorrow', '2026-11-30'],
    'ASK_TIME': ['08:00 AM', '09:00 AM'],
    'ASK_WAGE': ['900', '1000', '1200'],
    'ASK_FOOD': ['Yes', 'No'],
    'ASK_TRANSPORT': ['Yes', 'No'],
    'CONFIRM_JOB': ['Yes', 'No'],
    'POSTED_END': ['Post Another Job']
  }
};

// Global App State
const state = {
  worker: {
    sessionId: 'sess_w_' + Math.random().toString(36).substring(2, 9),
    phone: '9876543210',
    lang: 'ml',
    currentState: 'GREETING',
    slots: {},
    lastApplicationId: null,
    isSpeaking: false,
    isListening: false,
    matchedJobs: [],
    callActive: false,
    callSeconds: 0,
    currentAudio: null
  },
  owner: {
    sessionId: 'sess_o_' + Math.random().toString(36).substring(2, 9),
    phone: '9123456780',
    lang: 'en',
    currentState: 'GREETING',
    slots: {},
    lastJobId: null,
    isSpeaking: false,
    isListening: false,
    applicants: [],
    callActive: false,
    callSeconds: 0,
    currentAudio: null
  },
  stats: {
    open_jobs: 0,
    seats_filled: 0,
    seats_total: 0,
    hired_matches: 0,
    confirmed_payments: 0,
    open_disputes: 0
  },
  seenSmsIds: new Set(),
  speechSynthEnabled: true
};

let callTimerInterval = null;
let ownerCallTimerInterval = null;
let ttsPlaybackTimeout = null;

// Real Voice MediaRecorder & Audio Processing Engine (Groq Whisper ASR)
let micStream = null;
let activeRecorder = null;
let recordedChunks = [];
let audioContext = null;
let analyser = null;
let silenceTimeout = null;
let hasSpoken = false;
let vadInterval = null;
let isProcessingVoice = false;
let workerRec = null;
let ownerRec = null;

// Web Audio API Synthesizer
class AudioSynth {
  constructor() {
    this.ctx = null;
  }
  init() {
    if (!this.ctx) {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (AudioCtx) this.ctx = new AudioCtx();
    }
  }
  playChime(type = 'success') {
    try {
      this.init();
      if (!this.ctx) return;
      if (this.ctx.state === 'suspended') this.ctx.resume();

      const osc = this.ctx.createOscillator();
      const gain = this.ctx.createGain();
      osc.connect(gain);
      gain.connect(this.ctx.destination);

      const now = this.ctx.currentTime;
      if (type === 'success' || type === 'call_connect') {
        osc.frequency.setValueAtTime(523.25, now); // C5
        osc.frequency.setValueAtTime(659.25, now + 0.1); // E5
        osc.frequency.setValueAtTime(783.99, now + 0.2); // G5
        gain.gain.setValueAtTime(0.12, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.45);
        osc.start(now);
        osc.stop(now + 0.45);
      } else if (type === 'hangup') {
        osc.frequency.setValueAtTime(440, now);
        osc.frequency.setValueAtTime(330, now + 0.15);
        gain.gain.setValueAtTime(0.15, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.35);
        osc.start(now);
        osc.stop(now + 0.35);
      } else if (type === 'sms') {
        osc.frequency.setValueAtTime(587.33, now);
        osc.frequency.setValueAtTime(880, now + 0.1);
        gain.gain.setValueAtTime(0.1, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.3);
        osc.start(now);
        osc.stop(now + 0.3);
      } else if (type === 'alert') {
        osc.type = 'sawtooth';
        osc.frequency.setValueAtTime(350, now);
        osc.frequency.setValueAtTime(220, now + 0.15);
        gain.gain.setValueAtTime(0.15, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.4);
        osc.start(now);
        osc.stop(now + 0.4);
      }
    } catch {
      // Audio autoplay policy fallback
    }
  }
}

const synth = new AudioSynth();

// Dynamic Waveform Visualizer
class WaveformVisualizer {
  constructor(canvasId, color) {
    this.canvas = document.getElementById(canvasId);
    this.ctx = this.canvas ? this.canvas.getContext('2d') : null;
    this.color = color;
    this.bars = 32;
    this.active = false;
    this.speaking = false;
    this.phase = Math.random() * 10;
    this.heights = new Array(this.bars).fill(4);
    this.targetHeights = new Array(this.bars).fill(4);
    this.animate = this.animate.bind(this);
    if (this.ctx) {
      requestAnimationFrame(this.animate);
    }
  }

  setActive(active) {
    this.active = active;
  }

  setSpeaking(speaking) {
    this.speaking = speaking;
  }

  animate() {
    if (!this.ctx) return;
    const w = this.canvas.width;
    const h = this.canvas.height;
    this.ctx.clearRect(0, 0, w, h);

    this.phase += 0.08;
    const barWidth = (w / this.bars) - 2;

    for (let i = 0; i < this.bars; i++) {
      if (this.speaking || this.active) {
        const freq = Math.sin(this.phase * 2 + i * 0.4);
        const noise = Math.random() * 0.4;
        this.targetHeights[i] = Math.max(6, Math.min(h - 4, (freq * 0.5 + 0.5 + noise) * (h - 6)));
      } else {
        const wave = Math.sin(this.phase + i * 0.3) * 0.5 + 0.5;
        this.targetHeights[i] = 4 + wave * 6;
      }

      this.heights[i] += (this.targetHeights[i] - this.heights[i]) * 0.22;

      const barH = this.heights[i];
      const x = i * (barWidth + 2);
      const y = (h - barH) / 2;

      const grad = this.ctx.createLinearGradient(0, y, 0, y + barH);
      if (this.color === 'saffron') {
        grad.addColorStop(0, '#F59E0B');
        grad.addColorStop(1, '#D97706');
      } else {
        grad.addColorStop(0, '#10B981');
        grad.addColorStop(1, '#059669');
      }

      this.ctx.fillStyle = grad;
      this.ctx.beginPath();
      this.ctx.roundRect(x, y, barWidth, barH, 2);
      this.ctx.fill();
    }

    requestAnimationFrame(this.animate);
  }
}

let workerWave, ownerWave;

document.addEventListener('DOMContentLoaded', () => {
  initWaveforms();
  initSteppers();
  initEventListeners();
  initClock();
  startBackendPolling();
  bootstrapSessions();
});

function initWaveforms() {
  workerWave = new WaveformVisualizer('worker-waveform', 'saffron');
  ownerWave = new WaveformVisualizer('owner-waveform', 'emerald');
}

function initClock() {
  const update = () => {
    const now = new Date();
    const timeStr = now.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    const wc = document.getElementById('worker-clock');
    const oc = document.getElementById('owner-clock');
    if (wc) wc.textContent = timeStr;
    if (oc) oc.textContent = timeStr;
  };
  update();
  setInterval(update, 10000);
}

function initSteppers() {
  renderStepper('worker', WORKER_STATES, state.worker.currentState);
  renderStepper('owner', OWNER_STATES, state.owner.currentState);
  renderQuickChips('owner');
}

function renderStepper(role, statesList, activeState) {
  const rail = document.getElementById(`${role}-stepper-rail`);
  const pill = document.getElementById(`${role}-state-pill`);
  if (!rail || !pill) return;

  pill.textContent = activeState;
  rail.innerHTML = '';

  const activeIndex = statesList.indexOf(activeState);

  statesList.forEach((st, idx) => {
    const node = document.createElement('div');
    node.className = 'step-node';
    node.textContent = st;

    if (idx < activeIndex) {
      node.classList.add('completed');
      node.textContent = '✓ ' + st;
    } else if (idx === activeIndex) {
      node.classList.add(role === 'worker' ? 'active-saffron' : 'active-emerald');
    }

    rail.appendChild(node);
  });

  const activeNode = rail.querySelector(`.active-${role === 'worker' ? 'saffron' : 'emerald'}`);
  if (activeNode) {
    activeNode.scrollIntoView({ behavior: 'smooth', inline: 'center', block: 'nearest' });
  }
}

function renderQuickChips(role) {
  const rail = document.getElementById(`${role}-quick-chips`);
  if (!rail) return;

  rail.innerHTML = '';
  const current = state[role].currentState;
  const suggestions = (QUICK_SUGGESTIONS[role] && QUICK_SUGGESTIONS[role][current]) || ['Yes', 'No'];

  suggestions.forEach(text => {
    const chip = document.createElement('button');
    chip.type = 'button';
    chip.className = 'chip-btn';
    chip.textContent = text;
    chip.addEventListener('click', () => {
      const input = document.getElementById(`${role}-text-input`);
      if (input) {
        input.value = text;
        submitTurn(role, text);
      }
    });
    rail.appendChild(chip);
  });
}

function bootstrapSessions() {
  const ws = document.getElementById('worker-session-id');
  const os = document.getElementById('owner-session-id');
  if (ws) ws.textContent = `sess:${state.worker.sessionId.slice(-6)}`;
  if (os) os.textContent = `sess:${state.owner.sessionId.slice(-6)}`;
}

// ==========================================================================
// Real Voice-First Call Management for Worker ("Shramik")
// ==========================================================================

function startWorkerCall() {
  state.worker.callActive = true;
  state.worker.callSeconds = 0;
  synth.playChime('call_connect');

  // Reset to clean session if previous call was completed or not set
  if (!state.worker.sessionId || state.worker.currentState === 'APPLIED_END') {
    state.worker.sessionId = 'sess_w_' + Math.random().toString(36).substring(2, 9);
    state.worker.currentState = 'GREETING';
    state.worker.slots = {};
    state.worker.matchedJobs = [];
  }

  // Switch UI views
  const dialerView = document.getElementById('worker-dialer-view');
  const activeView = document.getElementById('worker-active-call-view');
  if (dialerView) dialerView.classList.add('hidden');
  if (activeView) activeView.classList.remove('hidden');

  // Status bar update
  const statusPill = document.getElementById('worker-call-status-pill');
  const statusText = document.getElementById('worker-call-status-text');
  const statusDot = document.getElementById('worker-call-dot');
  if (statusText) statusText.textContent = 'CALL CONNECTED';
  if (statusDot) {
    statusDot.className = 'dot-beacon emerald';
  }

  // Active language badge
  const langBadge = document.getElementById('worker-active-lang-badge');
  if (langBadge) langBadge.textContent = state.worker.lang.toUpperCase();

  // Session ID display
  const sessionEl = document.getElementById('worker-session-id');
  if (sessionEl) sessionEl.textContent = state.worker.sessionId;

  // Render initial state stepper
  renderStepper('worker', WORKER_STATES, state.worker.currentState);

  // Start call timer
  const timerEl = document.getElementById('worker-call-timer');
  if (timerEl) timerEl.textContent = '00:00';
  clearInterval(callTimerInterval);
  callTimerInterval = setInterval(() => {
    state.worker.callSeconds += 1;
    const mins = String(Math.floor(state.worker.callSeconds / 60)).padStart(2, '0');
    const secs = String(state.worker.callSeconds % 60).padStart(2, '0');
    if (timerEl) timerEl.textContent = `${mins}:${secs}`;
  }, 1000);

  // Play greeting
  const greetings = {
    'en': 'Welcome to DhvaniWork. Which language do you prefer: Hindi, Telugu, Malayalam, or English?',
    'hi': 'DhvaniWork mein aapka swagat hai. Aap kaunsi bhasha chahte hain: Hindi, Telugu, Malayalam, ya English?',
    'te': 'DhvaniWork ku swagatham. Mee language cheppandi: Hindi, Telugu, Malayalam, leda English?',
    'ml': 'DhvaniWork-ilekku swagatham. Ethu bhasha aanu vendathu: Hindi, Telugu, Malayalam, athava English?'
  };
  const greeting = greetings[state.worker.lang] || greetings['en'];
  updateWorkerPromptDisplay(greeting);
  renderWorkerActionSurface('GREETING');
  playSpokenVoice(greeting, state.worker.lang);
}

function endWorkerCall() {
  state.worker.callActive = false;
  synth.playChime('hangup');
  clearInterval(callTimerInterval);

  stopListening('worker', true);
  if (ttsPlaybackTimeout) {
    clearTimeout(ttsPlaybackTimeout);
    ttsPlaybackTimeout = null;
  }

  if (state.worker.currentAudio) {
    state.worker.currentAudio.pause();
    state.worker.currentAudio = null;
  }
  if (workerWave) {
    workerWave.setSpeaking(false);
    workerWave.setActive(false);
  }

  // Switch UI views back
  const dialerView = document.getElementById('worker-dialer-view');
  const activeView = document.getElementById('worker-active-call-view');
  if (dialerView) dialerView.classList.remove('hidden');
  if (activeView) activeView.classList.add('hidden');

  // Status bar reset
  const statusText = document.getElementById('worker-call-status-text');
  const statusDot = document.getElementById('worker-call-dot');
  if (statusText) statusText.textContent = 'CALL IDLE';
  if (statusDot) statusDot.className = 'dot-beacon saffron';

  showToast('Call Ended', `Call duration: ${state.worker.callSeconds}s. Session state preserved.`, 'saffron', '📵');
}

function updateWorkerPromptDisplay(text) {
  const el = document.getElementById('worker-current-prompt');
  if (el) el.textContent = text;
}

// Render Tactile Action Surface (Choice Triggers) for Worker Phone
function renderWorkerActionSurface(currentState, data = {}) {
  const surface = document.getElementById('worker-action-surface');
  if (!surface) return;
  surface.innerHTML = '';

  if (currentState === 'SELECT_JOB') {
    const jobs = (data.slots && data.slots.matched_jobs) || state.worker.matchedJobs || [];
    if (jobs.length === 0) {
      surface.innerHTML = `<div class="job-placeholder">No open jobs found in boundary. Say district or area to retry.</div>`;
      return;
    }

    const titleRow = document.createElement('div');
    titleRow.style.cssText = 'display: flex; justify-content: space-between; align-items: center; font-size: 11px; margin-bottom: 4px;';
    titleRow.innerHTML = `
      <span style="color: var(--accent-saffron); font-weight: 700;">CHOOSE LOCAL JOB:</span>
      <span class="boundary-badge">🛡️ Boundary Guard Active</span>
    `;
    surface.appendChild(titleRow);

    jobs.forEach((job, idx) => {
      const optNum = idx + 1;
      const card = document.createElement('div');
      card.className = 'top-k-job-item';
      const openSeats = job.open_seats !== undefined ? job.open_seats : (job.seats_total - job.seats_filled);

      card.innerHTML = `
        <div class="job-item-top">
          <span class="job-title">Option ${optNum}: ${escapeHtml(job.work_type)}</span>
          <span class="job-wage">₹${job.wage_per_day} / day</span>
        </div>
        <div class="job-meta-row">
          <span>📍 ${escapeHtml(job.area)}, ${escapeHtml(job.state)}</span>
          <span class="seat-pill">🪑 ${openSeats} / ${job.seats_total} Seats Open</span>
          <span>🕒 ${job.start_time || '08:00 AM'}</span>
        </div>
        <div class="job-actions-row">
          <button class="select-job-btn" style="width: 100%; padding: 7px; font-size: 12px;" data-opt="${optNum}">
            Select Option ${optNum} (1 दबाएं)
          </button>
        </div>
      `;

      card.querySelector('.select-job-btn').addEventListener('click', () => {
        submitTurn('worker', String(optNum));
      });
      surface.appendChild(card);
    });

  } else if (currentState === 'CONFIRM_APPLY') {
    const row = document.createElement('div');
    row.className = 'choice-grid-row';
    row.innerHTML = `
      <button class="choice-btn-confirm" id="btn-choice-yes">
        ✓ Confirm & Apply (हाँ / Yes)
      </button>
      <button class="choice-btn-decline" id="btn-choice-no">
        ✕ Decline (नहीं / No)
      </button>
    `;
    row.querySelector('#btn-choice-yes').addEventListener('click', () => submitTurn('worker', 'Yes'));
    row.querySelector('#btn-choice-no').addEventListener('click', () => submitTurn('worker', 'No'));
    surface.appendChild(row);

  } else {
    // Render contextual spoken chips
    const suggestions = (QUICK_SUGGESTIONS['worker'] && QUICK_SUGGESTIONS['worker'][currentState]) || ['Yes', 'No'];
    const chipsRow = document.createElement('div');
    chipsRow.className = 'quick-chips-rail';
    chipsRow.style.padding = '4px 0';

    suggestions.forEach(text => {
      const chip = document.createElement('button');
      chip.type = 'button';
      chip.className = 'chip-btn';
      chip.textContent = text;
      chip.addEventListener('click', () => submitTurn('worker', text));
      chipsRow.appendChild(chip);
    });
    surface.appendChild(chipsRow);
  }
}

// ==========================================================================
// Real Voice-First Call Management for Employer ("Owner")
// ==========================================================================

function startOwnerCall() {
  state.owner.callActive = true;
  state.owner.callSeconds = 0;
  synth.playChime('call_connect');

  // Reset to clean session if previous call was completed or not set
  if (!state.owner.sessionId || state.owner.currentState === 'POSTED_END') {
    state.owner.sessionId = 'sess_o_' + Math.random().toString(36).substring(2, 9);
    state.owner.currentState = 'GREETING';
    state.owner.slots = {};
  }

  // Switch UI views
  const dialerView = document.getElementById('owner-dialer-view');
  const activeView = document.getElementById('owner-active-call-view');
  if (dialerView) dialerView.classList.add('hidden');
  if (activeView) activeView.classList.remove('hidden');

  // Status bar update
  const statusText = document.getElementById('owner-call-status-text');
  const statusDot = document.getElementById('owner-call-dot');
  if (statusText) statusText.textContent = 'CALL CONNECTED';
  if (statusDot) statusDot.className = 'dot-beacon emerald';

  // Active language badge
  const langBadge = document.getElementById('owner-active-lang-badge');
  if (langBadge) langBadge.textContent = state.owner.lang.toUpperCase();

  // Session ID display
  const sessionEl = document.getElementById('owner-session-id');
  if (sessionEl) sessionEl.textContent = state.owner.sessionId;

  // Render initial state stepper
  renderStepper('owner', OWNER_STATES, state.owner.currentState);

  // Start call timer
  const timerEl = document.getElementById('owner-call-timer');
  if (timerEl) timerEl.textContent = '00:00';
  clearInterval(ownerCallTimerInterval);
  ownerCallTimerInterval = setInterval(() => {
    state.owner.callSeconds += 1;
    const mins = String(Math.floor(state.owner.callSeconds / 60)).padStart(2, '0');
    const secs = String(state.owner.callSeconds % 60).padStart(2, '0');
    if (timerEl) timerEl.textContent = `${mins}:${secs}`;
  }, 1000);

  // Play greeting
  const greetings = {
    'en': 'Welcome to DhvaniWork Employer Studio. Which language do you prefer: English, Hindi, Telugu, or Malayalam?',
    'hi': 'DhvaniWork Employer Helpline mein aapka swagat hai. Aap kaunsi bhasha mein baat karna chahte hain: Hindi, English, Telugu, ya Malayalam?',
    'te': 'DhvaniWork Employer Helpline ku swagatham. Meeru ye bhasha lo matladatharu: Telugu, English, Hindi, leda Malayalam?',
    'ml': 'DhvaniWork Employer Helpline-ilekku swagatham. Ethu bhasha aanu vendathu: Malayalam, English, Hindi, athava Telugu?'
  };
  const greeting = greetings[state.owner.lang] || greetings['en'];
  updateOwnerPromptDisplay(greeting);
  renderOwnerActionSurface('GREETING');
  playSpokenVoice(greeting, state.owner.lang, 'owner');
}

function endOwnerCall() {
  state.owner.callActive = false;
  synth.playChime('hangup');
  clearInterval(ownerCallTimerInterval);

  stopListening('owner', true);
  if (ttsPlaybackTimeout) {
    clearTimeout(ttsPlaybackTimeout);
    ttsPlaybackTimeout = null;
  }

  if (state.owner.currentAudio) {
    state.owner.currentAudio.pause();
    state.owner.currentAudio = null;
  }
  if (ownerWave) {
    ownerWave.setSpeaking(false);
    ownerWave.setActive(false);
  }

  // Switch UI views back
  const dialerView = document.getElementById('owner-dialer-view');
  const activeView = document.getElementById('owner-active-call-view');
  if (dialerView) dialerView.classList.remove('hidden');
  if (activeView) activeView.classList.add('hidden');

  // Status bar reset
  const statusText = document.getElementById('owner-call-status-text');
  const statusDot = document.getElementById('owner-call-dot');
  if (statusText) statusText.textContent = 'CALL IDLE';
  if (statusDot) statusDot.className = 'dot-beacon emerald';

  showToast('Employer Call Ended', `Call duration: ${state.owner.callSeconds}s. Session state preserved.`, 'emerald', '📵');
}

function updateOwnerPromptDisplay(text) {
  const el = document.getElementById('owner-current-prompt');
  if (el) el.textContent = text;
}

function renderOwnerActionSurface(currentState, data = {}) {
  const surface = document.getElementById('owner-action-surface');
  if (!surface) return;
  surface.innerHTML = '';

  if (currentState === 'CONFIRM_JOB') {
    const row = document.createElement('div');
    row.className = 'choice-grid-row';
    row.innerHTML = `
      <button class="choice-btn-confirm" id="btn-owner-choice-yes" style="background: linear-gradient(135deg, #059669, #10B981); width: 100%; padding: 10px; font-weight: 700;">
        ✓ Confirm & Post (हाँ / Post Job)
      </button>
      <button class="choice-btn-decline" id="btn-owner-choice-no" style="width: 100%; padding: 10px; font-weight: 700;">
        ✕ Cancel (नहीं / Cancel)
      </button>
    `;
    row.querySelector('#btn-owner-choice-yes').addEventListener('click', () => submitTurn('owner', 'Yes'));
    row.querySelector('#btn-owner-choice-no').addEventListener('click', () => submitTurn('owner', 'No'));
    surface.appendChild(row);
  } else {
    const suggestions = (QUICK_SUGGESTIONS['owner'] && QUICK_SUGGESTIONS['owner'][currentState]) || ['Yes', 'No'];
    const chipsRow = document.createElement('div');
    chipsRow.className = 'quick-chips-rail';
    chipsRow.style.padding = '4px 0';

    suggestions.forEach(text => {
      const chip = document.createElement('button');
      chip.type = 'button';
      chip.className = 'chip-btn';
      chip.textContent = text;
      chip.addEventListener('click', () => submitTurn('owner', text));
      chipsRow.appendChild(chip);
    });
    surface.appendChild(chipsRow);
  }
}

// Spoken Voice Audio Engine: Plays Edge-TTS with SpeechSynthesis fallback
function playSpokenVoice(text, lang = 'en', role = 'worker') {
  if (!text || !text.trim()) return;

  // 1. Mute/pause mic capture immediately so mic does not hear agent output
  stopListening('worker', true);
  stopListening('owner', true);

  const roleState = state[role];
  const wave = role === 'worker' ? workerWave : ownerWave;
  const waveState = document.getElementById(`${role}-wave-state`);

  roleState.isSpeaking = true;
  if (wave) wave.setSpeaking(true);
  if (waveState) waveState.textContent = `Agent Speaking (${lang.toUpperCase()})...`;

  if (ttsPlaybackTimeout) {
    clearTimeout(ttsPlaybackTimeout);
    ttsPlaybackTimeout = null;
  }

  const endState = role === 'worker' ? 'APPLIED_END' : 'POSTED_END';

  const onTtsFinished = () => {
    roleState.isSpeaking = false;
    if (wave) wave.setSpeaking(false);
    if (ttsPlaybackTimeout) {
      clearTimeout(ttsPlaybackTimeout);
      ttsPlaybackTimeout = null;
    }

    // Automatically re-enable listening if call is active and conversation is open
    if (roleState.callActive && roleState.currentState !== endState) {
      if (waveState) waveState.textContent = 'Listening (Speak now)...';
      setTimeout(() => {
        if (roleState.callActive && !roleState.isSpeaking) {
          startListening(role);
        }
      }, 350);
    } else if (roleState.currentState === endState) {
      if (waveState) waveState.textContent = 'Call Completed · SMS Sent';
    }
  };

  // Safety fallback timeout: unlock turn-taking after 9s max if audio events fail
  ttsPlaybackTimeout = setTimeout(() => {
    if (roleState.isSpeaking) {
      console.info('TTS safety timeout reached, unlocking turn-taking.');
      onTtsFinished();
    }
  }, 9000);

  // 1. Backend Edge-TTS neural audio endpoint
  const encodedText = encodeURIComponent(text.trim());
  const ttsUrl = `${API_BASE}/voice/tts?text=${encodedText}&lang=${lang}`;

  if (roleState.currentAudio) {
    roleState.currentAudio.pause();
    roleState.currentAudio = null;
  }

  const audio = new Audio(ttsUrl);
  roleState.currentAudio = audio;

  audio.onplay = () => {
    roleState.isSpeaking = true;
    if (wave) wave.setSpeaking(true);
    if (waveState) waveState.textContent = `Agent Speaking (${lang.toUpperCase()})...`;
  };

  audio.onended = () => {
    onTtsFinished();
  };

  audio.onerror = () => {
    console.info('Edge-TTS endpoint fallback -> using window.speechSynthesis');
    speakTextBrowser(text, lang, onTtsFinished, role);
  };

  audio.play().catch(e => {
    console.info('Audio autoplay prevented, falling back to speech synthesis:', e);
    speakTextBrowser(text, lang, onTtsFinished, role);
  });
}

function speakTextBrowser(text, lang = 'en', onEndCallback = null, role = 'worker') {
  if (!state.speechSynthEnabled || !('speechSynthesis' in window)) {
    if (onEndCallback) onEndCallback();
    return;
  }
  try {
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    const langMap = { 'en': 'en-IN', 'hi': 'hi-IN', 'te': 'te-IN', 'ml': 'ml-IN' };
    utterance.lang = langMap[lang] || 'en-IN';

    const wave = role === 'worker' ? workerWave : ownerWave;

    utterance.onstart = () => {
      state[role].isSpeaking = true;
      if (wave) wave.setSpeaking(true);
    };
    utterance.onend = () => {
      if (onEndCallback) onEndCallback();
      else {
        state[role].isSpeaking = false;
        if (wave) wave.setSpeaking(false);
      }
    };
    utterance.onerror = () => {
      if (onEndCallback) onEndCallback();
      else {
        state[role].isSpeaking = false;
        if (wave) wave.setSpeaking(false);
      }
    };
    window.speechSynthesis.speak(utterance);
  } catch (err) {
    console.warn('Speech synthesis failed:', err);
    if (onEndCallback) onEndCallback();
  }
}

// Submit a conversation turn to /sim/turn
async function submitTurn(role, text) {
  const roleState = state[role];
  const inputEl = document.getElementById(`${role}-text-input`);
  const wave = role === 'worker' ? workerWave : ownerWave;
  const ripple = document.getElementById(`${role}-ripple`);

  if (!text || !text.trim()) return;
  const cleanText = text.trim();

  // Stop mic listening cleanly before dispatching the turn
  stopListening(role, true);

  if (inputEl) inputEl.value = '';
  appendChatBubble(role, 'user', cleanText);

  wave.setActive(true);
  if (ripple) ripple.classList.add(role === 'worker' ? 'active-saffron' : 'active-emerald');

  const waveLabel = document.getElementById(`${role}-wave-state`);
  if (waveLabel) waveLabel.textContent = 'Voice Transmission: Processing...';

  try {
    const payload = {
      session_id: roleState.sessionId,
      phone: roleState.phone,
      role: role,
      transcript: cleanText,
      language_hint: roleState.lang
    };

    const res = await fetch(`${API_BASE}/sim/turn`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });

    if (!res.ok) {
      throw new Error(`Server returned HTTP ${res.status}`);
    }

    const data = await res.json();

    roleState.currentState = data.state;
    roleState.lang = data.language || roleState.lang;
    roleState.slots = data.slots || {};

    // Keep active language badge updated
    const langBadge = document.getElementById(`${role}-active-lang-badge`);
    if (langBadge) langBadge.textContent = roleState.lang.toUpperCase();

    renderStepper(role, role === 'worker' ? WORKER_STATES : OWNER_STATES, data.state);

    if (role === 'worker') {
      renderWorkerActionSurface(data.state, data);
    } else {
      renderOwnerActionSurface(data.state, data);
    }

    if (data.reply_text) {
      appendChatBubble(role, 'system', data.reply_text);
      if (role === 'worker') {
        updateWorkerPromptDisplay(data.reply_text);
      } else {
        updateOwnerPromptDisplay(data.reply_text);
      }
      playSpokenVoice(data.reply_text, data.language, role);
    }

    if (data.event) {
      handleSimEvent(data.event);
    }

    if (waveLabel && !state[role].isSpeaking) {
      waveLabel.textContent = `State: ${data.state} (Active)`;
    }
  } catch (err) {
    console.error(`Error submitting ${role} turn:`, err);
    appendChatBubble(role, 'system', `⚠️ Error: ${err.message}`);
    if (waveLabel) waveLabel.textContent = 'Connection Error';
  } finally {
    setTimeout(() => {
      wave.setActive(false);
      if (ripple) ripple.classList.remove('active-saffron', 'active-emerald');
    }, 500);
  }
}

function appendChatBubble(role, sender, text) {
  const stream = document.getElementById(`${role}-transcript-stream`);
  if (!stream) return;

  const bubble = document.createElement('div');
  bubble.className = `chat-bubble bubble-${sender}`;

  const textContent = document.createElement('div');
  textContent.textContent = text;
  bubble.appendChild(textContent);

  const meta = document.createElement('div');
  meta.className = 'bubble-meta';
  meta.textContent = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  bubble.appendChild(meta);

  stream.appendChild(bubble);
  stream.scrollTop = stream.scrollHeight;
}

function handleSimEvent(event) {
  synth.playChime('sms');

  if (event.type === 'job_posted') {
    showToast('Job Published & Broadcasted', `Job #${event.job_id.slice(0, 8)} posted with ${event.seats_total} open seats in ${event.state}.`, 'emerald', '🏗️');
    state.owner.lastJobId = event.job_id;
    triggerAdminSync();
  } else if (event.type === 'seat_booked' || event.type === 'application_created') {
    const isBooked = event.type === 'seat_booked';
    const title = isBooked ? 'Seat Confirmed & Booked!' : 'Worker Application Submitted';
    const desc = isBooked
      ? `Job #${(event.job_id || '').slice(0, 8)} booked! Remaining open seats: ${event.open_seats_remaining ?? 0}.`
      : `Application received for Job #${(event.job_id || '').slice(0, 8)}. Awaiting owner hire decision.`;

    showToast(title, desc, 'saffron', isBooked ? '✅' : '👷');
    state.worker.lastApplicationId = event.application_id;

    const tray = document.getElementById('worker-post-actions');
    if (tray) tray.classList.remove('hidden');

    addOwnerApplicantCard({
      id: event.application_id,
      worker_name: state.worker.slots.name || 'Ramesh Kumar',
      worker_phone: state.worker.phone,
      work_type: state.worker.slots.skill || 'Loading / Construction',
      status: event.status || 'hired'
    });

    triggerAdminSync();
  }
}

function addOwnerApplicantCard(app) {
  const list = document.getElementById('owner-applicants-list');
  if (!list) return;

  const placeholder = list.querySelector('.applicant-placeholder');
  if (placeholder) placeholder.remove();

  if (document.getElementById(`applicant-card-${app.id}`)) return;

  const card = document.createElement('div');
  card.className = 'applicant-card';
  card.id = `applicant-card-${app.id}`;

  card.innerHTML = `
    <div class="applicant-top">
      <span class="applicant-name">👷 ${escapeHtml(app.worker_name || 'Ramesh Kumar')}</span>
      <span class="applicant-status-tag ${app.status || 'interested'}" id="status-tag-${app.id}">${(app.status || 'interested').toUpperCase()}</span>
    </div>
    <div class="job-meta-row">
      <span>Skill: ${escapeHtml(app.work_type || 'Construction')}</span>
      <span>Phone: +91 ${escapeHtml(app.worker_phone || state.worker.phone)}</span>
    </div>
    <div class="applicant-btn-group" id="btn-group-${app.id}">
      <button class="hire-btn" data-id="${app.id}">
        ✓ Hire (Locks Seat)
      </button>
      <button class="reject-btn" data-id="${app.id}">
        ✕ Reject
      </button>
    </div>
  `;

  card.querySelector('.hire-btn').addEventListener('click', () => decideHire(app.id, true));
  card.querySelector('.reject-btn').addEventListener('click', () => decideHire(app.id, false));

  list.prepend(card);
}

async function decideHire(applicationId, hire) {
  try {
    const res = await fetch(`${API_BASE}/applications/${applicationId}/hire`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ hire, reason: hire ? 'Matched criteria' : 'Declined by employer' })
    });

    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || data.reason || 'Hire decision failed');

    synth.playChime(hire ? 'success' : 'alert');

    const statusTag = document.getElementById(`status-tag-${applicationId}`);
    const btnGroup = document.getElementById(`btn-group-${applicationId}`);

    if (hire) {
      if (statusTag) {
        statusTag.textContent = 'HIRED (SEAT LOCKED)';
        statusTag.className = 'applicant-status-tag hired';
      }
      if (btnGroup) {
        btnGroup.innerHTML = `<span style="color: var(--accent-emerald); font-size: 11px; font-weight: 700;">✓ Seat Locked (${data.seats_filled}/${data.seats_total})</span>`;
      }
      showToast('Seat Locked & Worker Hired', `Contract confirmed! ${data.seats_filled}/${data.seats_total} seats filled. SMS notification dispatched.`, 'emerald', '🤝');

      const ownerActions = document.getElementById('owner-post-actions');
      if (ownerActions) ownerActions.classList.remove('hidden');
      const workerActions = document.getElementById('worker-post-actions');
      if (workerActions) workerActions.classList.remove('hidden');

      state.worker.lastApplicationId = applicationId;
    } else {
      if (statusTag) {
        statusTag.textContent = 'REJECTED';
        statusTag.className = 'applicant-status-tag';
      }
      if (btnGroup) {
        btnGroup.innerHTML = `<span style="color: var(--text-muted); font-size: 11px;">Application declined</span>`;
      }
      showToast('Application Declined', 'Worker notified via SMS to explore next local match.', 'crimson', '✕');
    }

    triggerAdminSync();
  } catch (err) {
    showToast('Hire Action Failed', err.message, 'crimson', '⚠️');
  }
}

async function markAttendance() {
  let appId = state.worker.lastApplicationId;
  if (!appId) {
    const statsRes = await fetch(`${API_BASE}/admin/stats`);
    if (statsRes.ok) {
      const statsData = await statsRes.json();
      const hiredApp = (statsData.applications || []).find(a => a.status === 'hired' || a.status === 'completed');
      if (hiredApp) appId = hiredApp.id;
    }
  }

  if (!appId) {
    showToast('Attendance Notice', 'No active hired application found. Please run Preset 1, 2, and 3 first.', 'crimson', '⚠️');
    return;
  }

  try {
    const res = await fetch(`${API_BASE}/attendance`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ application_id: appId, check_in_method: 'voice' })
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Attendance check-in failed');

    synth.playChime('success');
    showToast('Voice Attendance Verified', `Worker check-in logged via Voice Biometrics.`, 'saffron', '📍');
    triggerAdminSync();
  } catch (err) {
    showToast('Attendance Failed', err.message, 'crimson', '⚠️');
  }
}

async function confirmPayment(actorRole, confirmed, disputeReason = null) {
  let appId = state.worker.lastApplicationId;
  if (!appId) {
    const statsRes = await fetch(`${API_BASE}/admin/stats`);
    if (statsRes.ok) {
      const statsData = await statsRes.json();
      const hiredApp = (statsData.applications || []).find(a => a.status === 'hired' || a.status === 'completed');
      if (hiredApp) appId = hiredApp.id;
    }
  }

  if (!appId) {
    showToast('Payment Notice', 'No active application found to settle payment.', 'crimson', '⚠️');
    return;
  }

  try {
    const payload = {
      application_id: appId,
      actor_role: actorRole,
      confirmed: confirmed,
      amount: 900,
      upi_txn_id: 'UPI' + Math.floor(1000000000 + Math.random() * 9000000000),
      dispute_reason: disputeReason
    };

    const res = await fetch(`${API_BASE}/payments/confirm`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });

    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Payment confirmation failed');

    if (confirmed) {
      synth.playChime('success');
      const isDualDone = data.status === 'confirmed';
      const msg = isDualDone
        ? `Dual-authorization complete! ₹${data.amount} settled to Worker UPI. Work history updated.`
        : `${actorRole === 'worker' ? 'Worker' : 'Owner'} confirmed ₹${data.amount}. Awaiting second party confirmation.`;
      showToast('UPI Payment Status', msg, 'emerald', '💳');
    } else {
      synth.playChime('alert');
      showToast('Dispute Flagged', `Payment disputed by ${actorRole}. Dispute Ticket #${data.dispute_id.slice(0, 8)} opened in Judge Drawer.`, 'crimson', '⚠️');
    }

    triggerAdminSync();
  } catch (err) {
    showToast('Payment Failed', err.message, 'crimson', '⚠️');
  }
}

// Polling & Live Stats Sync (/admin/stats)
let isSyncing = false;
async function triggerAdminSync() {
  if (isSyncing) return;
  isSyncing = true;
  const start = performance.now();

  try {
    const healthRes = await fetch(`${API_BASE}/health`);
    const ping = Math.round(performance.now() - start);

    const pingEl = document.getElementById('health-ping');
    const healthDot = document.getElementById('health-dot');
    const healthText = document.getElementById('health-text');

    if (healthRes.ok) {
      if (pingEl) pingEl.textContent = `${ping}ms`;
      if (healthDot) healthDot.className = 'status-dot pulse-green';
      if (healthText) healthText.textContent = 'FastAPI: Connected';
    }

    const statsRes = await fetch(`${API_BASE}/admin/stats`);
    if (statsRes.ok) {
      const data = await statsRes.json();
      updateDashboardData(data);
    }
  } catch (err) {
    const healthDot = document.getElementById('health-dot');
    const healthText = document.getElementById('health-text');
    if (healthDot) healthDot.className = 'status-dot pulse-red';
    if (healthText) healthText.textContent = 'FastAPI: Disconnected';
  } finally {
    isSyncing = false;
  }
}

function startBackendPolling() {
  triggerAdminSync();
  setInterval(triggerAdminSync, 2000);
}

function updateDashboardData(data) {
  const counts = data.counts || {};

  animateNumber('kpi-open-jobs', counts.open_jobs || 0);
  animateNumber('kpi-hired-matches', counts.hired_matches || 0);
  animateNumber('kpi-confirmed-payments', counts.confirmed_payments || 0);
  animateNumber('kpi-open-disputes', counts.open_disputes || 0);

  const jobs = data.jobs || [];
  let totalSeats = 0;
  let filledSeats = 0;
  jobs.forEach(j => {
    totalSeats += j.seats_total || 0;
    filledSeats += j.seats_filled || 0;
  });

  animateNumber('kpi-seats-filled', filledSeats);
  const seatsSub = document.getElementById('kpi-seats-sub');
  if (seatsSub) seatsSub.textContent = `${totalSeats} total seats`;

  const ownerSeatsBadge = document.getElementById('owner-seats-badge');
  if (ownerSeatsBadge) ownerSeatsBadge.textContent = `Seats: ${filledSeats}/${totalSeats} Filled`;

  const countSms = document.getElementById('count-sms');
  const countJobs = document.getElementById('count-jobs');
  const countHistory = document.getElementById('count-history');
  const countDisputes = document.getElementById('count-disputes');

  if (countSms) countSms.textContent = data.sms_logs ? data.sms_logs.length : 0;
  if (countJobs) countJobs.textContent = jobs.length;
  if (countHistory) countHistory.textContent = data.work_history ? data.work_history.length : 0;
  if (countDisputes) countDisputes.textContent = data.disputes ? data.disputes.length : 0;

  renderSmsLogsTable(data.sms_logs || []);
  renderActiveJobsTable(jobs);
  renderWorkHistoryTable(data.work_history || []);
  renderDisputesTable(data.disputes || []);

  if (data.applications && data.applications.length > 0) {
    const latestApp = data.applications[0];
    if (latestApp) {
      state.worker.lastApplicationId = latestApp.id;
      if (!document.getElementById(`applicant-card-${latestApp.id}`)) {
        addOwnerApplicantCard(latestApp);
      }
    }
  }
}

function renderSmsLogsTable(logs) {
  const tbody = document.getElementById('sms-table-body');
  if (!tbody) return;

  if (logs.length === 0) {
    tbody.innerHTML = `<tr><td colspan="4" class="empty-cell">Waiting for state turns to trigger SMS...</td></tr>`;
    return;
  }

  tbody.innerHTML = '';
  logs.forEach(item => {
    if (!state.seenSmsIds.has(item.id)) {
      state.seenSmsIds.add(item.id);
      showToast(
        `SMS → ${item.role ? item.role.toUpperCase() : 'USER'} (${item.recipient_phone})`,
        item.message,
        item.role === 'owner' ? 'emerald' : 'saffron',
        '📱'
      );
    }

    const tr = document.createElement('tr');
    tr.innerHTML = `
      <td style="color: var(--text-muted);">${formatTime(item.created_at)}</td>
      <td style="font-weight: 600;">+91 ${escapeHtml(item.recipient_phone)}</td>
      <td><span class="badge-role ${item.role || 'worker'}">${escapeHtml(item.role || 'user')}</span></td>
      <td style="color: #FFFFFF;">${escapeHtml(item.message)}</td>
    `;
    tbody.appendChild(tr);
  });
}

function renderActiveJobsTable(jobs) {
  const tbody = document.getElementById('jobs-table-body');
  if (!tbody) return;

  if (jobs.length === 0) {
    tbody.innerHTML = `<tr><td colspan="6" class="empty-cell">No jobs in database. Use Preset 1 to seed immediately.</td></tr>`;
    return;
  }

  tbody.innerHTML = '';
  jobs.forEach(job => {
    const pct = job.seats_total > 0 ? Math.round((job.seats_filled / job.seats_total) * 100) : 0;
    const tr = document.createElement('tr');
    tr.innerHTML = `
      <td style="font-weight: 700; color: #FFFFFF;">${escapeHtml(job.work_type)}</td>
      <td>${escapeHtml(job.area)}, ${escapeHtml(job.state)}</td>
      <td>${job.work_date}</td>
      <td style="color: var(--accent-emerald); font-weight: 700;">₹${job.wage_per_day}</td>
      <td>
        <div class="seat-progress-bar">
          <div class="seat-track">
            <div class="seat-fill-emerald" style="width: ${pct}%;"></div>
          </div>
          <span style="font-size: 11px; white-space: nowrap;">${job.seats_filled} / ${job.seats_total} Seats</span>
        </div>
      </td>
      <td>
        <span class="badge-role ${job.status === 'open' ? 'worker' : 'owner'}">${escapeHtml(job.status)}</span>
      </td>
    `;
    tbody.appendChild(tr);
  });
}

function renderWorkHistoryTable(history) {
  const tbody = document.getElementById('history-table-body');
  if (!tbody) return;

  if (history.length === 0) {
    tbody.innerHTML = `<tr><td colspan="6" class="empty-cell">Complete a job and dual-confirm UPI payment to populate ledger.</td></tr>`;
    return;
  }

  tbody.innerHTML = '';
  history.forEach(item => {
    const tr = document.createElement('tr');
    tr.innerHTML = `
      <td style="font-weight: 700; color: #FFFFFF;">👷 ${escapeHtml(item.name || 'Worker')}</td>
      <td>+91 ${escapeHtml(item.phone || '--')}</td>
      <td style="font-weight: 700;">${item.total_jobs}</td>
      <td style="color: var(--accent-emerald); font-weight: 700;">₹${Number(item.total_earnings).toLocaleString('en-IN')}</td>
      <td>${item.last_work_date || 'Today'}</td>
      <td><span style="color: var(--accent-saffron);">★ 4.9 / 5.0</span></td>
    `;
    tbody.appendChild(tr);
  });
}

function renderDisputesTable(disputes) {
  const tbody = document.getElementById('disputes-table-body');
  if (!tbody) return;

  if (disputes.length === 0) {
    tbody.innerHTML = `<tr><td colspan="5" class="empty-cell">Zero active disputes. Operational health 100%.</td></tr>`;
    return;
  }

  tbody.innerHTML = '';
  disputes.forEach(disp => {
    const tr = document.createElement('tr');
    tr.innerHTML = `
      <td style="font-weight: 700; color: var(--accent-crimson);">${disp.id.slice(0, 8)}...</td>
      <td style="color: #FFFFFF; font-weight: 700;">₹${disp.amount || 900}</td>
      <td style="color: var(--text-secondary);">${escapeHtml(disp.reason)}</td>
      <td><span class="badge-role" style="background: var(--accent-crimson-subtle); color: var(--accent-crimson);">${disp.status.toUpperCase()}</span></td>
      <td style="color: var(--text-muted);">${formatTime(disp.created_at)}</td>
    `;
    tbody.appendChild(tr);
  });
}

function animateNumber(elementId, targetValue) {
  const el = document.getElementById(elementId);
  if (!el) return;
  const current = parseInt(el.textContent, 10) || 0;
  if (current === targetValue) return;

  const duration = 500;
  const startTime = performance.now();

  function step(now) {
    const progress = Math.min((now - startTime) / duration, 1);
    const ease = 1 - Math.pow(1 - progress, 3);
    el.textContent = Math.round(current + (targetValue - current) * ease);
    if (progress < 1) requestAnimationFrame(step);
  }
  requestAnimationFrame(step);
}

function showToast(title, message, theme = 'emerald', icon = '💬') {
  const container = document.getElementById('toast-stream');
  if (!container) return;

  const toast = document.createElement('div');
  toast.className = `toast-card ${theme}-toast`;
  toast.innerHTML = `
    <div class="toast-icon">${icon}</div>
    <div class="toast-content">
      <div class="toast-title">${escapeHtml(title)}</div>
      <div class="toast-message">${escapeHtml(message)}</div>
      <div class="toast-time">${new Date().toLocaleTimeString()}</div>
    </div>
  `;

  container.appendChild(toast);
  setTimeout(() => {
    toast.style.opacity = '0';
    toast.style.transform = 'translateX(60px)';
    setTimeout(() => toast.remove(), 300);
  }, 4500);
}

function addSafeListener(id, event, handler) {
  const el = document.getElementById(id);
  if (el) el.addEventListener(event, handler);
}

function initEventListeners() {
  // Start & End Worker Call buttons
  addSafeListener('btn-start-worker-call', 'click', startWorkerCall);
  addSafeListener('btn-end-worker-call', 'click', endWorkerCall);

  // Start & End Owner Call buttons
  addSafeListener('btn-start-owner-call', 'click', startOwnerCall);
  addSafeListener('btn-end-owner-call', 'click', endOwnerCall);

  // Replay TTS buttons
  addSafeListener('btn-replay-agent-tts', 'click', () => {
    const el = document.getElementById('worker-current-prompt');
    const text = el ? el.textContent : '';
    playSpokenVoice(text, state.worker.lang, 'worker');
  });

  addSafeListener('btn-replay-owner-tts', 'click', () => {
    const el = document.getElementById('owner-current-prompt');
    const text = el ? el.textContent : '';
    playSpokenVoice(text, state.owner.lang, 'owner');
  });

  // Language selectors in dialer (Worker)
  document.querySelectorAll('.dial-lang-btn:not(.owner-lang-btn)').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.dial-lang-btn:not(.owner-lang-btn)').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      state.worker.lang = btn.dataset.lang;
    });
  });

  // Language selectors in dialer (Owner)
  document.querySelectorAll('.dial-lang-btn.owner-lang-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.dial-lang-btn.owner-lang-btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      state.owner.lang = btn.dataset.lang;
    });
  });

  // Worker Form Input
  const workerForm = document.getElementById('worker-input-form');
  if (workerForm) {
    workerForm.addEventListener('submit', (e) => {
      e.preventDefault();
      const input = document.getElementById('worker-text-input');
      const text = input ? input.value.trim() : '';

      if (state.worker.isListening) {
        // Manual "Done Speaking" action while listening/recording
        stopListening('worker', false);
        if (text && (!activeRecorder || activeRecorder.state === 'inactive')) {
          submitTurn('worker', text);
        }
      } else if (text) {
        submitTurn('worker', text);
      }
    });
  }

  // Owner Form Input
  const ownerForm = document.getElementById('owner-input-form');
  if (ownerForm) {
    ownerForm.addEventListener('submit', (e) => {
      e.preventDefault();
      const input = document.getElementById('owner-text-input');
      const text = input ? input.value.trim() : '';

      if (state.owner.isListening) {
        // Manual "Done Speaking" action while listening/recording
        stopListening('owner', false);
        if (text && (!activeRecorder || activeRecorder.state === 'inactive')) {
          submitTurn('owner', text);
        }
      } else if (text) {
        submitTurn('owner', text);
      }
    });
  }

  // Speech Recognition & Real Audio Capture
  setupSpeechRecognition('worker');
  setupSpeechRecognition('owner');

  // Phone input changes
  addSafeListener('worker-phone', 'change', (e) => {
    state.worker.phone = e.target.value.trim() || '9876543210';
  });
  addSafeListener('owner-phone', 'change', (e) => {
    state.owner.phone = e.target.value.trim() || '9123456780';
  });

  // Post Actions
  addSafeListener('btn-worker-attendance', 'click', markAttendance);
  addSafeListener('btn-worker-pay-confirm', 'click', () => confirmPayment('worker', true));
  addSafeListener('btn-owner-pay-confirm', 'click', () => confirmPayment('owner', true));
  addSafeListener('btn-owner-dispute', 'click', () => {
    const reason = prompt('Enter dispute reason (e.g. Worker left 2 hours early):', 'Disputed hours worked');
    if (reason) confirmPayment('owner', false, reason);
  });

  // Drawer Tabs
  document.querySelectorAll('.drawer-tab').forEach(tab => {
    tab.addEventListener('click', () => {
      document.querySelectorAll('.drawer-tab').forEach(t => t.classList.remove('active'));
      document.querySelectorAll('.tab-view').forEach(v => v.classList.remove('active'));
      tab.classList.add('active');
      const target = document.getElementById(`tab-${tab.dataset.tab}`);
      if (target) target.classList.add('active');
    });
  });

  // Presets
  initPitchPresets();
}

// ==========================================================================
// Real Microphone Capture & Groq Whisper ASR Integration
// ==========================================================================

async function startListening(role) {
  const roleState = state[role];
  if (roleState.isSpeaking || isProcessingVoice) return;
  if (roleState.isListening) return;

  const micBtn = document.getElementById(`${role}-mic-btn`);
  const sendBtn = document.getElementById(`${role}-send-btn`);
  const wave = role === 'worker' ? workerWave : ownerWave;
  const waveState = document.getElementById(`${role}-wave-state`);

  roleState.isListening = true;
  hasSpoken = false;

  if (micBtn) {
    micBtn.classList.add('recording');
    micBtn.title = 'Listening... Click to finish speaking';
  }
  if (sendBtn) {
    sendBtn.textContent = 'Done Speaking';
    sendBtn.classList.add('recording-active');
  }
  if (wave) wave.setActive(true);
  if (waveState) waveState.textContent = 'Listening (Speak now)...';

  // 1. Try real getUserMedia + MediaRecorder with silence detection
  try {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      throw new Error('getUserMedia not available');
    }

    if (!micStream || !micStream.active) {
      micStream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true
        }
      });
    }

    // Set up AudioContext Analyser for real-time volume detection (VAD)
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (AudioCtx) {
      if (!audioContext || audioContext.state === 'closed') {
        audioContext = new AudioCtx();
      }
      if (audioContext.state === 'suspended') {
        await audioContext.resume();
      }
      analyser = audioContext.createAnalyser();
      analyser.fftSize = 512;
      const source = audioContext.createMediaStreamSource(micStream);
      source.connect(analyser);

      clearInterval(vadInterval);
      const dataArray = new Float32Array(analyser.fftSize);

      vadInterval = setInterval(() => {
        if (!state[role].isListening) {
          clearInterval(vadInterval);
          return;
        }

        analyser.getFloatTimeDomainData(dataArray);
        let sumSquares = 0;
        for (let i = 0; i < dataArray.length; i++) {
          sumSquares += dataArray[i] * dataArray[i];
        }
        const rms = Math.sqrt(sumSquares / dataArray.length);

        if (rms > 0.02) {
          hasSpoken = true;
          if (silenceTimeout) {
            clearTimeout(silenceTimeout);
            silenceTimeout = null;
          }
          if (waveState) waveState.textContent = 'Voice detected... (Listening)';
        } else if (hasSpoken && rms < 0.015) {
          // Automatic silence detection: ~1.2s silence after speech stops recording automatically
          if (!silenceTimeout) {
            silenceTimeout = setTimeout(() => {
              if (state[role].isListening) {
                console.info('VAD silence detected (~1.2s). Finalizing voice turn...');
                stopListening(role, false);
              }
            }, 1200);
          }
        }
      }, 100);
    }

    // Determine supported MediaRecorder mimeType
    let mimeType = 'audio/webm;codecs=opus';
    if (typeof MediaRecorder !== 'undefined') {
      if (!MediaRecorder.isTypeSupported(mimeType)) {
        mimeType = MediaRecorder.isTypeSupported('audio/webm') ? 'audio/webm' : '';
      }
    }

    recordedChunks = [];
    activeRecorder = mimeType ? new MediaRecorder(micStream, { mimeType }) : new MediaRecorder(micStream);

    activeRecorder.ondataavailable = (event) => {
      if (event.data && event.data.size > 0) {
        recordedChunks.push(event.data);
      }
    };

    activeRecorder.onstop = async () => {
      clearInterval(vadInterval);
      if (silenceTimeout) {
        clearTimeout(silenceTimeout);
        silenceTimeout = null;
      }

      const mime = activeRecorder ? (activeRecorder.mimeType || 'audio/webm') : 'audio/webm';
      const audioBlob = new Blob(recordedChunks, { type: mime });
      recordedChunks = [];

      const input = document.getElementById(`${role}-text-input`);
      const manualText = input ? input.value.trim() : '';

      if (audioBlob.size > 1500 && hasSpoken) {
        await processRecordedVoice(role, audioBlob, manualText);
      } else if (manualText) {
        submitTurn(role, manualText);
      } else if (audioBlob.size > 2000) {
        await processRecordedVoice(role, audioBlob, manualText);
      } else {
        if (waveState) waveState.textContent = 'Tap mic or say option below';
      }
    };

    activeRecorder.start(250);
  } catch (err) {
    console.warn(`MediaRecorder unavailable (${err.message}). Starting Web Speech API fallback.`);
    startWebSpeechFallback(role);
  }
}

function stopListening(role, cancel = false) {
  const roleState = state[role];
  roleState.isListening = false;

  clearInterval(vadInterval);
  if (silenceTimeout) {
    clearTimeout(silenceTimeout);
    silenceTimeout = null;
  }

  const micBtn = document.getElementById(`${role}-mic-btn`);
  if (micBtn) {
    micBtn.classList.remove('recording');
    micBtn.title = 'Speak to Agent';
  }
  const sendBtn = document.getElementById(`${role}-send-btn`);
  if (sendBtn) {
    sendBtn.textContent = 'Say';
    sendBtn.classList.remove('recording-active');
  }
  const wave = role === 'worker' ? workerWave : ownerWave;
  if (wave && !roleState.isSpeaking) wave.setActive(false);

  // Stop Web Speech fallback if active
  const rec = role === 'worker' ? workerRec : ownerRec;
  if (rec) {
    try {
      if (cancel) rec.abort();
      else rec.stop();
    } catch (e) {}
  }

  // Stop MediaRecorder
  if (activeRecorder && activeRecorder.state !== 'inactive') {
    if (cancel) {
      recordedChunks = [];
      try { activeRecorder.stop(); } catch (e) {}
    } else {
      try { activeRecorder.stop(); } catch (e) {}
    }
  }
}

async function processRecordedVoice(role, audioBlob, fallbackText = '') {
  isProcessingVoice = true;
  const waveState = document.getElementById(`${role}-wave-state`);
  const inputEl = document.getElementById(`${role}-text-input`);
  if (waveState) waveState.textContent = 'Transcribing voice via Groq Whisper...';

  try {
    const formData = new FormData();
    formData.append('file', audioBlob, 'speech.webm');
    // On GREETING, omit language so Groq Whisper accurately detects any language
    if (state[role].currentState !== 'GREETING') {
      formData.append('language', state[role].lang);
    }

    const res = await fetch(`${API_BASE}/voice/transcribe`, {
      method: 'POST',
      body: formData
    });

    if (!res.ok) {
      throw new Error(`Groq Whisper returned HTTP ${res.status}`);
    }

    const data = await res.json();
    const transcript = (data.transcript || '').trim();

    if (transcript) {
      if (inputEl) inputEl.value = transcript;
      if (waveState) waveState.textContent = `Heard: "${transcript}"`;
      await submitTurn(role, transcript);
    } else if (fallbackText) {
      await submitTurn(role, fallbackText);
    } else {
      if (waveState) waveState.textContent = 'Could not understand audio. Try again or tap chip.';
    }
  } catch (err) {
    console.warn('Voice transcription failed:', err);
    if (fallbackText) {
      await submitTurn(role, fallbackText);
    } else {
      if (waveState) waveState.textContent = 'Voice error. Type or tap option below.';
    }
  } finally {
    isProcessingVoice = false;
  }
}

function startWebSpeechFallback(role) {
  const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SpeechRec) {
    const waveState = document.getElementById(`${role}-wave-state`);
    if (waveState) waveState.textContent = 'Mic unavailable. Type answer or tap chip below.';
    return;
  }

  const rec = role === 'worker' ? workerRec : ownerRec;
  if (!rec) return;

  try {
    const langMap = { 'hi': 'hi-IN', 'te': 'te-IN', 'ml': 'ml-IN', 'en': 'en-IN' };
    rec.lang = langMap[state[role].lang] || 'en-IN';
    rec.start();
  } catch (err) {
    console.debug(`Web Speech start skipped for ${role}:`, err.message);
  }
}

function setupSpeechRecognition(role) {
  const micBtn = document.getElementById(`${role}-mic-btn`);
  if (!micBtn) return;

  const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (SpeechRec) {
    try {
      const rec = new SpeechRec();
      rec.continuous = false;
      rec.interimResults = true;

      rec.onstart = () => {
        state[role].isListening = true;
        micBtn.classList.add('recording');
        micBtn.title = 'Listening... Click to finish speaking';
        const sendBtn = document.getElementById(`${role}-send-btn`);
        if (sendBtn) {
          sendBtn.textContent = 'Done Speaking';
          sendBtn.classList.add('recording-active');
        }
        const wave = role === 'worker' ? workerWave : ownerWave;
        if (wave) wave.setActive(true);
        const waveState = document.getElementById(`${role}-wave-state`);
        if (waveState) waveState.textContent = 'Listening (Speak now)...';
      };

      rec.onresult = (event) => {
        let interim = '';
        let final = '';
        for (let i = event.resultIndex; i < event.results.length; ++i) {
          if (event.results[i].isFinal) {
            final += event.results[i][0].transcript;
          } else {
            interim += event.results[i][0].transcript;
          }
        }

        const input = document.getElementById(`${role}-text-input`);
        const transcript = (final || interim).trim();
        if (input && transcript) {
          input.value = transcript;
        }

        if (final.trim()) {
          stopListening(role, false);
          submitTurn(role, final.trim());
        }
      };

      rec.onend = () => {
        state[role].isListening = false;
        micBtn.classList.remove('recording');
        micBtn.title = 'Speak to Agent';
        const sendBtn = document.getElementById(`${role}-send-btn`);
        if (sendBtn) {
          sendBtn.textContent = 'Say';
          sendBtn.classList.remove('recording-active');
        }
        const wave = role === 'worker' ? workerWave : ownerWave;
        if (wave && !state[role].isSpeaking) wave.setActive(false);
      };

      rec.onerror = (e) => {
        if (e.error !== 'no-speech' && e.error !== 'aborted') {
          console.warn(`Web Speech on ${role}:`, e.error);
        }
        stopListening(role, true);
      };

      if (role === 'worker') workerRec = rec;
      else ownerRec = rec;
    } catch (err) {
      console.warn(`Web Speech setup failed for ${role}:`, err);
    }
  }

  micBtn.addEventListener('click', () => {
    if (state[role].isListening) {
      // User tapped mic button while recording -> finish turn
      const input = document.getElementById(`${role}-text-input`);
      const val = input ? input.value.trim() : '';
      stopListening(role, false);
      if (val && (!activeRecorder || activeRecorder.state === 'inactive')) {
        submitTurn(role, val);
      }
    } else {
      if (state[role].isSpeaking && state[role].currentAudio) {
        state[role].currentAudio.pause();
        state[role].currentAudio = null;
        state[role].isSpeaking = false;
      }
      startListening(role);
    }
  });
}

// 60-Second Demo Pitch Presets
function initPitchPresets() {
  // Preset 1: Seed Kochi Owner Job
  addSafeListener('btn-preset-seed', 'click', async () => {
    showToast('Executing Preset 1', 'Owner posting a 3-seat job in Kochi...', 'emerald', '⚡');

    state.owner.sessionId = 'sess_o_' + Math.random().toString(36).substring(2, 9);
    state.owner.currentState = 'GREETING';
    const sessEl = document.getElementById('owner-session-id');
    if (sessEl) sessEl.textContent = `sess:${state.owner.sessionId.slice(-6)}`;
    const streamEl = document.getElementById('owner-transcript-stream');
    if (streamEl) streamEl.innerHTML = '<div class="chat-timestamp">Voice Session Initialized</div>';
    renderStepper('owner', OWNER_STATES, 'GREETING');

    const steps = [
      'English',
      'Masonry Construction',
      '3',
      'Kerala',
      'Ernakulam',
      'Aluva',
      'Today',
      '08:00 AM',
      '900',
      'Yes',
      'Yes',
      'Yes'
    ];

    for (const text of steps) {
      await submitTurn('owner', text);
      await sleep(150);
    }

    synth.playChime('success');
    showToast('Preset 1 Complete', 'Kochi Job published (3 open seats @ ₹900/day).', 'emerald', '✓');
    triggerAdminSync();
  });

  // Preset 2: Worker Places Voice Call & Applies
  addSafeListener('btn-preset-worker', 'click', async () => {
    showToast('Placing Voice Call', 'Worker dialing DhvaniWork Helpline in Malayalam...', 'saffron', '📞');

    // Fresh worker session
    state.worker.sessionId = 'sess_w_' + Math.random().toString(36).substring(2, 9);
    state.worker.currentState = 'GREETING';
    const sessEl = document.getElementById('worker-session-id');
    if (sessEl) sessEl.textContent = `sess:${state.worker.sessionId.slice(-6)}`;
    const streamEl = document.getElementById('worker-transcript-stream');
    if (streamEl) streamEl.innerHTML = '<div class="chat-timestamp">Voice Session Initialized</div>';
    renderStepper('worker', WORKER_STATES, 'GREETING');

    // Open active call screen
    startWorkerCall();
    await sleep(400);

    const steps = [
      'Malayalam',
      'Ramesh Kumar',
      'Construction',
      'Kerala',
      'Ernakulam',
      'Aluva',
      'Today',
      '08:00 AM',
      '850',
      '1',
      'Yes'
    ];

    for (const text of steps) {
      await submitTurn('worker', text);
      await sleep(180);
    }

    synth.playChime('success');
    showToast('Preset 2 Complete', 'Application submitted to Kochi Owner via Voice Call!', 'saffron', '✓');
    triggerAdminSync();
  });

  // Preset 3: Owner Hires & Locks Seat
  addSafeListener('btn-preset-hire', 'click', async () => {
    showToast('Executing Preset 3', 'Owner hiring first applicant and locking seat...', 'emerald', '⚡');

    let appId = state.worker.lastApplicationId;
    if (!appId) {
      const res = await fetch(`${API_BASE}/admin/stats`);
      if (res.ok) {
        const data = await res.json();
        const apps = data.applications || [];
        const interested = apps.find(a => a.status === 'interested') || apps[0];
        if (interested) appId = interested.id;
      }
    }

    if (appId) {
      await decideHire(appId, true);
    } else {
      showToast('Preset 3 Notice', 'No applicant found. Run Preset 1 & 2 first!', 'crimson', '⚠️');
    }
  });

  // Preset 4: Attend & Pay
  addSafeListener('btn-preset-attend', 'click', async () => {
    showToast('Executing Preset 4', 'Checking in worker attendance & dual-confirming UPI payment...', 'emerald', '⚡');
    await markAttendance();
    await sleep(300);
    await confirmPayment('worker', true);
    await sleep(300);
    await confirmPayment('owner', true);
  });

  // Preset 5: Test Cross-State Boundary Block
  addSafeListener('btn-preset-cross', 'click', async () => {
    showToast('Testing Cross-State Block', 'Worker searching from West Bengal against Kerala jobs...', 'crimson', '🛡️');

    state.worker.sessionId = 'sess_w_wb_' + Math.random().toString(36).substring(2, 6);
    state.worker.currentState = 'GREETING';
    const sessEl = document.getElementById('worker-session-id');
    if (sessEl) sessEl.textContent = `sess:${state.worker.sessionId.slice(-6)}`;
    const streamEl = document.getElementById('worker-transcript-stream');
    if (streamEl) streamEl.innerHTML = '<div class="chat-timestamp">Cross-State Boundary Test Session</div>';
    renderStepper('worker', WORKER_STATES, 'GREETING');

    startWorkerCall();
    await sleep(300);

    const steps = [
      'Hindi',
      'Subhash Roy',
      'Construction',
      'West Bengal',
      'Kolkata',
      'Howrah',
      'Today',
      '08:00 AM',
      '800'
    ];

    for (const text of steps) {
      await submitTurn('worker', text);
      await sleep(150);
    }

    showToast('Boundary Guard Active', 'Kerala jobs correctly blocked for West Bengal worker to protect local labor markets.', 'crimson', '🛡️');
  });

  // Reset Sessions
  addSafeListener('btn-reset-sessions', 'click', () => {
    state.worker.sessionId = 'sess_w_' + Math.random().toString(36).substring(2, 9);
    state.owner.sessionId = 'sess_o_' + Math.random().toString(36).substring(2, 9);
    state.worker.currentState = 'GREETING';
    state.owner.currentState = 'GREETING';
    state.worker.lastApplicationId = null;
    state.owner.lastJobId = null;

    endWorkerCall();

    const wStream = document.getElementById('worker-transcript-stream');
    if (wStream) wStream.innerHTML = '<div class="chat-timestamp">Session Reset • Voice Ready</div>';
    const oStream = document.getElementById('owner-transcript-stream');
    if (oStream) oStream.innerHTML = '<div class="chat-timestamp">Session Reset • Voice Ready</div>';
    const oAppList = document.getElementById('owner-applicants-list');
    if (oAppList) oAppList.innerHTML = '<div class="applicant-placeholder">Incoming applications appear here.</div>';

    const wPost = document.getElementById('worker-post-actions');
    if (wPost) wPost.classList.add('hidden');
    const oPost = document.getElementById('owner-post-actions');
    if (oPost) oPost.classList.add('hidden');

    initSteppers();
    bootstrapSessions();
    showToast('Simulator Reset', 'Worker & Owner session IDs regenerated.', 'emerald', '🔄');
  });
}

function sleep(ms) {
  return new Promise(resolve => setTimeout(resolve, ms));
}

function escapeHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}

function formatTime(isoStr) {
  if (!isoStr) return '--';
  try {
    const d = new Date(isoStr);
    return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  } catch {
    return isoStr;
  }
}
