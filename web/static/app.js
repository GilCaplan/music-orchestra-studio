/* Music Orchestra Studio — app.js */
'use strict';

/* ── State ─────────────────────────────────────────────────────────── */
let instruments = {};     // { piano: { tunes: [...] }, ... }
let tracks      = {};     // { piano_1: { instrument_type, notes, ... }, ... }
let pianoRoll   = null;   // PianoRoll instance
let timeline    = null;   // Timeline instance
let editingTrackId = null;
let midiPreviewData = null; // { save_path, tracks: [...] }

const INST_BADGES = {
  piano:'🎹', violin:'🎻', cello:'🎻', flute:'🪈', saxophone:'🎷',
  trumpet:'🎺', guitar:'🎸', bass:'🎸', drums:'🥁',
};
const INST_COLORS = {
  piano:'#ffffff', violin:'#fbbf24', cello:'#f59e0b', flute:'#67e8f9',
  saxophone:'#c084fc', trumpet:'#f87171', guitar:'#86efac', bass:'#4ade80', drums:'#93c5fd',
};

/* ── Helpers ───────────────────────────────────────────────────────── */
async function apiFetch(url, method='GET', body=null) {
  const opts = { method, headers: {} };
  if (method === 'GET') opts.cache = 'no-store';
  if (body) { opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(body); }
  try {
    const r = await fetch(url, opts);
    return await r.json();
  } catch (e) { return { error: e.message }; }
}
function setPlayer(id, url) {
  const el = document.getElementById(id);
  if (!el) return;
  // Cache-bust so the browser always fetches the freshly rendered WAV
  const bust = url.includes('?') ? `${url}&t=${Date.now()}` : `${url}?t=${Date.now()}`;
  el.innerHTML = `<audio controls src="${bust}" style="width:100%"></audio>`;
  const a = el.querySelector('audio');
  // Apply current playback volume to new audio elements
  const vol = parseFloat(document.getElementById('playback-vol')?.value ?? 1);
  if (a) a.volume = vol;
  if (a && timeline) {
    const bpm = parseInt(document.getElementById('master-bpm')?.value || 120);
    timeline.bindAudio(a, bpm);
  }
}
function setError(id, msg) { document.getElementById(id).innerHTML = `<div class="status-err">✗ ${msg}</div>`; }

/* ── Toast Notifications ───────────────────────────────────────────── */
function showToast(msg, type='info', duration=3000) {
  const c = document.getElementById('toast-container');
  const t = document.createElement('div');
  t.className = `toast toast-${type}`;
  t.textContent = msg;
  c.appendChild(t);
  setTimeout(() => { t.classList.add('toast-out'); setTimeout(() => t.remove(), 300); }, duration);
}

/* ── Init ──────────────────────────────────────────────────────────── */
async function init() {
  const data = await apiFetch('/api/instruments');
  instruments = data.instruments || data || {};

  const res = await apiFetch('/api/tracks');
  tracks = res || {};

  renderTrackManager();
  initTimeline();
  renderQuickPlay();

  const clips = await apiFetch('/api/clips');
  renderClips(clips.clips || []);

  // Set up nav highlight
  setupNavHighlight();
}
document.addEventListener('DOMContentLoaded', init);

/* ── Nav highlight ─────────────────────────────────────────────────── */
function setupNavHighlight() {
  const nav = document.getElementById('section-nav');
  if (!nav) return;
  const links = nav.querySelectorAll('a');
  const obs = new IntersectionObserver(entries => {
    entries.forEach(e => {
      if (e.isIntersecting) {
        links.forEach(l => l.classList.remove('active'));
        const link = nav.querySelector(`a[href="#${e.target.id}"]`);
        if (link) link.classList.add('active');
      }
    });
  }, { rootMargin: '-40% 0px -55% 0px' });
  document.querySelectorAll('main > section').forEach(s => obs.observe(s));
}

/* ── Track Manager ─────────────────────────────────────────────────── */
function renderTrackManager() {
  const list = document.getElementById('track-list');
  const ids = Object.keys(tracks);
  if (!ids.length) { list.innerHTML = '<div class="empty-state">No tracks yet — add one above or import MIDI</div>'; return; }
  list.innerHTML = ids.map(id => buildTrackRow(id, tracks[id])).join('');
}

function buildTrackRow(id, t) {
  const inst = t.instrument_type || 'piano';
  const badge = INST_BADGES[inst] || '🎵';
  const color = INST_COLORS[inst] || '#888';
  const active = t.is_active !== false;
  const tunes = instruments[inst]?.tunes || [];
  const tuneOpts = tunes.map(tn => `<option value="${tn}" ${tn===t.selected_tune?'selected':''}>${tn.replace(/_/g,' ')}</option>`).join('');
  const editing = editingTrackId === id;
  return `
    <div class="track-row ${editing?'editing':''}" data-track-id="${id}"
         oncontextmenu="showTrackMenu(event,'${id}')">
      <input type="checkbox" class="track-active-toggle" ${active?'checked':''}
             onchange="toggleActive('${id}',this.checked)">
      <div class="track-color-dot" style="color:${color};background:${color}"></div>
      <span class="track-inst-badge">${badge}</span>
      <span class="track-label">${t.label || id}</span>
      <span class="track-type-badge">${inst}</span>
      <select class="track-tune-sel" onchange="selectTune('${id}',this.value)">
        <option value="">— tune —</option>${tuneOpts}
      </select>
      <div class="track-controls">
        <div class="track-slider-group">
          <span>Vol</span>
          <input type="range" min="0" max="1" step="0.05" value="${t.volume||0.8}"
                 onchange="setTrackParam('${id}','volume',this.value)">
          <span class="track-slider-val">${(t.volume||0.8).toFixed(2)}</span>
        </div>
        <div class="track-slider-group">
          <span>Pan</span>
          <input type="range" min="-1" max="1" step="0.1" value="${t.pan||0}"
                 onchange="setTrackParam('${id}','pan',this.value)">
          <span class="track-slider-val">${(t.pan||0).toFixed(1)}</span>
        </div>
        <div class="track-slider-group">
          <span>Rev</span>
          <input type="range" min="0" max="1" step="0.05" value="${t.reverb||0.15}"
                 onchange="setTrackParam('${id}','reverb',this.value)">
          <span class="track-slider-val">${(t.reverb||0.15).toFixed(2)}</span>
        </div>
      </div>
      <div class="track-actions">
        <button class="btn-sm" onclick="editTrack('${id}')" title="Piano Roll">✏ Edit</button>
        <button class="btn-play-sm" onclick="playTrack('${id}')" title="Solo play">▶</button>
        <button class="btn-sm" onclick="showTrackMenu(event,'${id}')" title="More…">⋮</button>
        <button class="btn-sm" onclick="deleteTrack('${id}')" style="color:var(--red)" title="Delete">✕</button>
      </div>
    </div>`;
}

/* ── Track Context Menu ────────────────────────────────────────────── */
function showTrackMenu(e, trackId) {
  e.preventDefault(); e.stopPropagation();
  const menu = document.getElementById('track-context-menu');
  menu.innerHTML = `
    <div class="context-menu-item" onclick="trackAction('${trackId}','quantize')"><span class="ctx-icon">⊞</span>Quantize Notes<span class="ctx-key">grid</span></div>
    <div class="context-menu-item" onclick="trackAction('${trackId}','humanize')"><span class="ctx-icon">🎲</span>Humanize</div>
    <div class="context-menu-item" onclick="trackAction('${trackId}','transpose')"><span class="ctx-icon">↕</span>Transpose…</div>
    <div class="context-menu-divider"></div>
    <div class="context-menu-item" onclick="trackAction('${trackId}','change_instrument')"><span class="ctx-icon">🎵</span>Change Instrument…</div>
    <div class="context-menu-item" onclick="trackAction('${trackId}','velocity_scale')"><span class="ctx-icon">📊</span>Scale Velocity…</div>
    <div class="context-menu-item" onclick="trackAction('${trackId}','time_stretch')"><span class="ctx-icon">⏱</span>Time Stretch…</div>
    <div class="context-menu-divider"></div>
    <div class="context-menu-item" onclick="trackAction('${trackId}','reverse')"><span class="ctx-icon">↩</span>Reverse</div>
    <div class="context-menu-item" onclick="trackAction('${trackId}','split')"><span class="ctx-icon">✂</span>Split at Beat…</div>
    <div class="context-menu-divider"></div>
    <div class="context-menu-item" onclick="trackAction('${trackId}','refine')"><span class="ctx-icon">✦</span>AI Refine…</div>
    <div class="context-menu-divider"></div>
    <div class="context-menu-item" onclick="deleteTrack('${trackId}')" style="color:var(--red)"><span class="ctx-icon">🗑</span>Delete Track</div>
  `;
  menu.style.display = 'block';
  menu.style.left = Math.min(e.clientX, window.innerWidth - 220) + 'px';
  menu.style.top =  Math.min(e.clientY, window.innerHeight - 400) + 'px';
  const close = () => { menu.style.display = 'none'; document.removeEventListener('click', close); };
  setTimeout(() => document.addEventListener('click', close), 10);
}

async function trackAction(trackId, action) {
  document.getElementById('track-context-menu').style.display = 'none';
  let body = {};
  if (action === 'transpose') {
    const s = prompt('Semitones (negative = down):', '0');
    if (s === null) return;
    body.semitones = parseInt(s) || 0;
  } else if (action === 'change_instrument') {
    const i = prompt('New instrument (piano, violin, cello, flute, saxophone, trumpet, guitar, bass, drums):');
    if (!i) return;
    body.instrument = i.trim().toLowerCase();
  } else if (action === 'velocity_scale') {
    const f = prompt('Velocity factor (>1 louder, <1 softer):', '1.2');
    if (f === null) return;
    body.factor = parseFloat(f) || 1.0;
  } else if (action === 'time_stretch') {
    const f = prompt('Time factor (2 = half speed, 0.5 = double speed):', '1.0');
    if (f === null) return;
    body.factor = parseFloat(f) || 1.0;
  } else if (action === 'split') {
    const b = prompt('Split at beat:', '8');
    if (b === null) return;
    body.at_beat = parseFloat(b) || 8;
  } else if (action === 'refine') {
    const instr = prompt('AI instruction (e.g. "Make it jazzier"):');
    if (!instr) return;
    showToast('Sending to AI…', 'info');
    const res = await apiFetch(`/api/track/${trackId}/refine`, 'POST', { instruction: instr });
    if (res.error) { showToast(res.error, 'error'); return; }
    showToast(`Refined! ${res.note_count} notes`, 'success');
    if (res.audio_url) setPlayer('orchestra-player', res.audio_url);
    const tr = await apiFetch('/api/tracks');
    tracks = tr || {};
    renderTrackManager();
    refreshTimeline();
    return;
  } else if (action === 'quantize') {
    body.grid = 0.5;
  } else if (action === 'humanize') {
    body.amount = 0.3;
  }

  const res = await apiFetch(`/api/track/${trackId}/${action}`, 'POST', body);
  if (res.error) { showToast(res.error, 'error'); return; }
  showToast(`${action} applied`, 'success');

  // Refresh
  const tr = await apiFetch('/api/tracks');
  tracks = tr || {};
  renderTrackManager();
  refreshTimeline();
}

/* ── Track CRUD ────────────────────────────────────────────────────── */
async function addTrack() {
  const inst = document.getElementById('add-inst').value;
  const res = await apiFetch('/api/tracks/add', 'POST', { instrument: inst });
  if (res.error) { showToast(res.error, 'error'); return; }
  tracks[res.track_id] = res;
  renderTrackManager();
  showToast(`Added ${inst} track`, 'success');
  await refreshTimeline();
}

async function deleteTrack(id) {
  document.getElementById('track-context-menu').style.display = 'none';
  const res = await apiFetch(`/api/tracks/${id}`, 'DELETE');
  if (res.ok) {
    delete tracks[id];
    if (editingTrackId === id) closePianoRoll();
    renderTrackManager();
    refreshTimeline();
    showToast('Track deleted', 'info');
  }
}

async function toggleActive(id, active) {
  await apiFetch('/api/settings', 'POST', { track_id: id, is_active: active });
  if (tracks[id]) tracks[id].is_active = active;
  refreshTimeline();
}

async function selectTune(id, tune) {
  if (!tune) return;
  await apiFetch(`/api/track/${id}/load_tune`, 'POST', { tune: tune });
  showToast(`Loaded tune: ${tune.replace(/_/g,' ')}`, 'info');
  const res = await apiFetch('/api/tracks');
  tracks = res || {};
  renderTrackManager();
  refreshTimeline();
}

async function setTrackParam(id, param, val) {
  // Backend expects 0-100 scale for volume/pan/reverb
  const body = { track_id: id };
  const fv = parseFloat(val);
  if (param === 'volume') body.volume = Math.round(fv * 100);
  else if (param === 'pan') body.pan = Math.round(fv * 100);
  else if (param === 'reverb') body.reverb = Math.round(fv * 100);
  else body[param] = fv;
  await apiFetch('/api/settings', 'POST', body);
  if (tracks[id]) tracks[id][param] = fv;
  // Update display
  const row = document.querySelector(`.track-row[data-track-id="${id}"]`);
  if (row) {
    const sliders = row.querySelectorAll('.track-slider-group');
    sliders.forEach(sg => {
      const label = sg.querySelector('span')?.textContent;
      const input = sg.querySelector('input');
      const valSpan = sg.querySelector('.track-slider-val');
      if (input && valSpan && parseFloat(input.value) === parseFloat(val)) {
        if (param === 'pan') valSpan.textContent = parseFloat(val).toFixed(1);
        else valSpan.textContent = parseFloat(val).toFixed(2);
      }
    });
  }
}

async function playTrack(id) {
  showToast('Rendering track…', 'info');
  const res = await apiFetch(`/api/track/${id}/render`, 'POST');
  if (res.error) { showToast(res.error, 'error'); return; }
  setPlayer('orchestra-player', res.audio_url);
}

/* ── Undo / Redo ───────────────────────────────────────────────────── */
async function undoTrack() {
  const id = editingTrackId || Object.keys(tracks)[0];
  if (!id) { showToast('No track to undo', 'info'); return; }
  const res = await apiFetch('/api/undo', 'POST', { track_id: id });
  if (res.error) { showToast(res.error, 'info'); return; }
  showToast(`Undo: ${res.note_count} notes`, 'success');
  const tr = await apiFetch('/api/tracks');
  tracks = tr || {};
  renderTrackManager();
  refreshTimeline();
  if (editingTrackId === id && pianoRoll) reloadPianoRoll(id);
}

async function redoTrack() {
  const id = editingTrackId || Object.keys(tracks)[0];
  if (!id) return;
  const res = await apiFetch('/api/redo', 'POST', { track_id: id });
  if (res.error) { showToast(res.error, 'info'); return; }
  showToast(`Redo: ${res.note_count} notes`, 'success');
  const tr = await apiFetch('/api/tracks');
  tracks = tr || {};
  renderTrackManager();
  refreshTimeline();
  if (editingTrackId === id && pianoRoll) reloadPianoRoll(id);
}

/* ── Piano Roll ────────────────────────────────────────────────────── */
function editTrack(id) {
  const section = document.getElementById('piano-roll-section');
  section.style.display = '';
  editingTrackId = id;
  document.getElementById('roll-title').textContent = `— ${tracks[id]?.label || id}`;
  renderTrackManager();

  const canvas = document.getElementById('piano-roll-canvas');
  const track = tracks[id];
  const bpm = track?.bpm || 120;
  const totalBeats = Math.max(16, Math.ceil((track?.total_beats || 16) / 4) * 4 + 8);

  pianoRoll = new PianoRoll(canvas, {
    totalBeats, bpm,
    onDirty:  () => document.getElementById('dirty-ind').style.display = '',
    onSelect: n => showNoteProps(n),
    onChange: notes => syncTimelineFromNotes(id, notes),
  });
  pianoRoll.setNotes(track?.notes || []);
  section.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function reloadPianoRoll(id) {
  const track = tracks[id];
  if (pianoRoll && track) {
    pianoRoll.setNotes(track.notes || []);
  }
}

function closePianoRoll() {
  document.getElementById('piano-roll-section').style.display = 'none';
  editingTrackId = null;
  pianoRoll = null;
  renderTrackManager();
}

function showNoteProps(n) {
  const el = document.getElementById('note-props');
  if (!n) { el.style.display = 'none'; return; }
  el.style.display = '';
  document.getElementById('np-pitch').value = n.raw_input || '';
  document.getElementById('np-dur').value   = n.duration_beats || 1;
  const vel = n.velocity ?? 1.0;
  document.getElementById('np-vel').value   = vel;
  document.getElementById('np-vel-lbl').textContent = parseFloat(vel).toFixed(1) + '×';
  const vol = n.volume ?? 1.0;
  document.getElementById('np-vol').value   = vol;
  document.getElementById('np-vol-lbl').textContent = Math.round(vol * 100) + '%';
}

let _noteEditTimer = null;
function updateSelectedNote() {
  if (!pianoRoll) return;
  const vel = parseFloat(document.getElementById('np-vel').value);
  const vol = parseFloat(document.getElementById('np-vol').value);
  document.getElementById('np-vel-lbl').textContent = vel.toFixed(1) + '×';
  document.getElementById('np-vol-lbl').textContent = Math.round(vol * 100) + '%';
  pianoRoll.updateSelectedNote({
    noteName: document.getElementById('np-pitch').value,
    duration: parseFloat(document.getElementById('np-dur').value),
    velocity: vel,
    volume:   vol,
  });
  // Debounced auto-save so undo stack on server stays in sync
  clearTimeout(_noteEditTimer);
  _noteEditTimer = setTimeout(() => { if (editingTrackId) saveNotesOnly(); }, 800);
}

async function saveAndRenderTrack() {
  if (!editingTrackId || !pianoRoll) return;
  const notes = pianoRoll.getNotes();
  showToast('Saving…', 'info');
  const res = await apiFetch(`/api/track/${editingTrackId}/notes`, 'PUT', { notes });
  if (res.error) { showToast(res.error, 'error'); return; }
  document.getElementById('dirty-ind').style.display = 'none';
  const tr = await apiFetch('/api/tracks');
  tracks = tr || {};
  renderTrackManager();
  // Render the full orchestra mix so arrangement audio and playhead stay in sync
  await playOrchestra();
}

async function saveNotesOnly() {
  if (!editingTrackId || !pianoRoll) return;
  const notes = pianoRoll.getNotes();
  const res = await apiFetch(`/api/track/${editingTrackId}/notes`, 'PUT', { notes });
  if (res.error) { showToast(res.error, 'error'); return; }
  document.getElementById('dirty-ind').style.display = 'none';
  showToast('Notes saved', 'success');
  const tr = await apiFetch('/api/tracks');
  tracks = tr || {};
  refreshTimeline();
}

/* ── Orchestra ─────────────────────────────────────────────────────── */
function setMasterBpm(val) {
  document.getElementById('master-bpm-display').textContent = val;
  // Update BPM on all tracks
  const bpm = parseInt(val);
  Object.keys(tracks).forEach(id => {
    apiFetch('/api/settings', 'POST', { track_id: id, bpm: bpm });
  });
}

async function playOrchestra() {
  showToast('Rendering orchestra…', 'info');
  const bpm = parseInt(document.getElementById('master-bpm')?.value || 120);
  const res = await apiFetch('/api/orchestra', 'POST', { bpm });
  if (res.error) { showToast(res.error, 'error'); return; }
  // Show player in both the orchestra section and the arrangement section
  setPlayer('orchestra-player', res.audio_url);
  setPlayer('arrangement-player', res.audio_url);
  await refreshTimeline();
  showToast('Playing!', 'success');
}

function setPlaybackVolume(val) {
  const v = parseFloat(val);
  document.getElementById('playback-vol-lbl').textContent = Math.round(v * 100) + '%';
  // Apply to every audio element currently in the page
  document.querySelectorAll('audio').forEach(a => { a.volume = v; });
}

function toggleRollHelp() {
  const el = document.getElementById('roll-help');
  if (el) el.style.display = el.style.display === 'none' ? '' : 'none';
}

function setTimelineZoom(val) {
  document.getElementById('tl-zoom-lbl').textContent = parseFloat(val).toFixed(1) + '×';
  if (timeline) timeline.setZoom(val);
}

async function stopOrchestra() {
  // Audio plays in browser, nothing server-side to stop
  const audio = document.querySelector('#orchestra-player audio');
  if (audio) { audio.pause(); audio.currentTime = 0; }
}

async function exportWav() {
  showToast('Exporting WAV…', 'info');
  const bpm = parseInt(document.getElementById('master-bpm')?.value || 120);
  const res = await apiFetch('/api/orchestra', 'POST', { bpm });
  if (res.error) { showToast(res.error, 'error'); return; }
  if (res.audio_url) {
    const a = document.createElement('a');
    a.href = res.audio_url; a.download = 'orchestra.wav'; a.click();
    showToast('WAV exported!', 'success');
  }
}

/* ── Song Synthesis ────────────────────────────────────────────────── */
function switchSynthTab(tab, btn) {
  document.querySelectorAll('#synth-section .tab-btn').forEach(b => b.classList.remove('active'));
  if (btn) btn.classList.add('active');
  ['chords','tab','notes'].forEach(t => {
    const el = document.getElementById(`synth-${t}`);
    if (el) { el.classList.toggle('active', t === tab); el.style.display = t === tab ? '' : 'none'; }
  });
}

async function synthChords() {
  const text = document.getElementById('chord-input')?.value?.trim();
  if (!text) { showToast('Enter chords first', 'error'); return; }
  showToast('Building chords…', 'info');
  const res = await apiFetch('/api/synth', 'POST', {
    type: 'chord', data: text,
    instrument: document.getElementById('chord-inst')?.value || 'piano',
    bpm: parseInt(document.getElementById('chord-bpm')?.value || 120),
    beats_per_chord: parseInt(document.getElementById('chord-beats')?.value || 4),
    add_bass: document.getElementById('chord-bass')?.checked ?? true,
    add_drums: document.getElementById('chord-drums')?.checked ?? true,
  });
  if (res.error) { showToast(res.error, 'error'); return; }
  if (res.audio_url) setPlayer('synth-player', res.audio_url);
  document.getElementById('synth-result').innerHTML = `<div class="status-ok">✓ ${Object.keys(res.tracks||{}).length} track(s) built</div>`;
  Object.assign(tracks, res.tracks || {});
  renderTrackManager();
  refreshTimeline();
  showToast('Chords built!', 'success');
}

async function synthTab() {
  const text = document.getElementById('tab-input')?.value?.trim();
  if (!text) { showToast('Enter tab first', 'error'); return; }
  showToast('Building tab…', 'info');
  const res = await apiFetch('/api/synth', 'POST', {
    type: 'tab', data: text,
    instrument: document.getElementById('tab-inst')?.value || 'guitar',
    bpm: parseInt(document.getElementById('tab-bpm')?.value || 120),
  });
  if (res.error) { showToast(res.error, 'error'); return; }
  if (res.audio_url) setPlayer('synth-player', res.audio_url);
  document.getElementById('synth-result').innerHTML = '<div class="status-ok">✓ Tab built</div>';
  Object.assign(tracks, res.tracks || {});
  renderTrackManager();
  refreshTimeline();
}

async function synthNotes() {
  const text = document.getElementById('notes-input')?.value?.trim();
  if (!text) { showToast('Enter notes first', 'error'); return; }
  showToast('Building notes…', 'info');
  const res = await apiFetch('/api/synth', 'POST', {
    type: 'notes', data: text,
    instrument: document.getElementById('notes-inst')?.value || 'piano',
    bpm: parseInt(document.getElementById('notes-bpm')?.value || 120),
  });
  if (res.error) { showToast(res.error, 'error'); return; }
  if (res.audio_url) setPlayer('synth-player', res.audio_url);
  document.getElementById('synth-result').innerHTML = '<div class="status-ok">✓ Notes built</div>';
  Object.assign(tracks, res.tracks || {});
  renderTrackManager();
  refreshTimeline();
}

/* ── Clips ─────────────────────────────────────────────────────────── */
async function saveClip() {
  const name = document.getElementById('clip-name')?.value?.trim();
  if (!name) { showToast('Enter a clip name', 'error'); return; }
  const res = await apiFetch('/api/clips', 'POST', { name });
  if (res.error) { showToast(res.error, 'error'); return; }
  showToast(`Saved: ${name}`, 'success');
  document.getElementById('clip-name').value = '';
  const c = await apiFetch('/api/clips');
  renderClips(c.clips || []);
}

function renderClips(clips) {
  const grid = document.getElementById('clips-grid');
  if (!clips.length) { grid.innerHTML = '<div class="empty-state">No saved clips</div>'; return; }
  grid.innerHTML = clips.map(c => `
    <div class="clip-card">
      <div class="clip-name">${c.name || c}</div>
      <div class="clip-meta">${c.date || ''}</div>
      <div class="clip-actions">
        <button class="btn-sm" onclick="loadClip('${c.name||c}')">📂 Load</button>
        <button class="btn-sm" onclick="exportClip('${c.name||c}')">⬇ Export</button>
        <button class="btn-sm" style="color:var(--red)" onclick="deleteClip('${c.name||c}')">🗑</button>
      </div>
    </div>
  `).join('');
}

async function loadClip(name) {
  showToast('Loading clip…', 'info');
  const res = await apiFetch(`/api/clips/${encodeURIComponent(name)}/load`, 'POST');
  if (res.error) { showToast(res.error, 'error'); return; }
  tracks = res.tracks || {};
  renderTrackManager();
  refreshTimeline();
  if (res.bpm) {
    document.getElementById('master-bpm').value = res.bpm;
    document.getElementById('master-bpm-display').textContent = res.bpm;
  }
  showToast(`Loaded: ${name}`, 'success');
}

async function deleteClip(name) {
  const res = await apiFetch(`/api/clips/${encodeURIComponent(name)}`, 'DELETE');
  if (res.ok) {
    showToast('Clip deleted', 'info');
    const c = await apiFetch('/api/clips');
    renderClips(c.clips || []);
  }
}

async function exportClip(name) {
  showToast('Exporting clip…', 'info');
  const res = await apiFetch(`/api/clips/${encodeURIComponent(name)}/export`, 'POST');
  if (res.error) { showToast(res.error, 'error'); return; }
  if (res.audio_url) {
    const a = document.createElement('a');
    a.href = res.audio_url; a.download = `${name}.wav`; a.click();
    showToast('Exported!', 'success');
  }
}

/* ── MIDI Upload ───────────────────────────────────────────────────── */
function handleDragOver(e) {
  e.preventDefault();
  document.getElementById('upload-drop-zone').classList.add('drag-over');
}
function handleDragLeave(e) {
  document.getElementById('upload-drop-zone').classList.remove('drag-over');
}
function handleDrop(e) {
  e.preventDefault();
  document.getElementById('upload-drop-zone').classList.remove('drag-over');
  const file = e.dataTransfer?.files?.[0];
  if (file) handleMidiFile(file);
}

async function handleMidiFile(file) {
  if (!file) return;
  showToast('Previewing MIDI…', 'info');
  // Use preview endpoint
  const form = new FormData();
  form.append('file', file);
  try {
    const r = await fetch('/api/upload/preview', { method: 'POST', body: form });
    const res = await r.json();
    if (res.error) { showToast(res.error, 'error'); return; }
    showMidiPreview(res);
  } catch (e) {
    showToast(e.message, 'error');
  }
}

function showMidiPreview(data) {
  midiPreviewData = data;
  document.getElementById('midi-preview-info').innerHTML =
    `<strong>${data.filename}</strong> · ${data.bpm} BPM · ${data.tracks.length} track(s)`;
  const list = document.getElementById('midi-preview-tracks');
  list.innerHTML = data.tracks.map(t => `
    <div class="modal-track-item">
      <label>
        <input type="checkbox" checked value="${t.original_id}">
        <span class="track-inst-badge">${INST_BADGES[t.instrument_type]||'🎵'}</span>
        <span>${t.label}</span>
      </label>
      <span class="modal-track-meta">${t.note_count} notes · ${t.total_beats}b</span>
    </div>
  `).join('');
  document.getElementById('midi-preview-modal').style.display = '';
}

function closeMidiPreview() {
  document.getElementById('midi-preview-modal').style.display = 'none';
  midiPreviewData = null;
}

async function importSelectedMidiTracks() {
  if (!midiPreviewData) return;
  const selected = [...document.querySelectorAll('#midi-preview-tracks input:checked')]
    .map(el => el.value);
  if (!selected.length) { showToast('Select at least one track', 'error'); return; }
  showToast('Importing tracks…', 'info');
  const res = await apiFetch('/api/upload/selective', 'POST', {
    save_path: midiPreviewData.save_path,
    selected,
  });
  closeMidiPreview();
  if (res.error) { showToast(res.error, 'error'); return; }
  Object.assign(tracks, res.tracks || {});
  if (res.bpm) {
    document.getElementById('master-bpm').value = res.bpm;
    document.getElementById('master-bpm-display').textContent = res.bpm;
  }
  renderTrackManager();
  refreshTimeline();
  showToast(`Imported ${selected.length} track(s)!`, 'success');
}

/* ── Quick Play ────────────────────────────────────────────────────── */
function renderQuickPlay() {
  const grid = document.getElementById('tune-grid');
  const filter = document.getElementById('tune-inst-filter');
  // Build filter options
  filter.innerHTML = '<option value="all">All instruments</option>' +
    Object.keys(instruments).map(i => `<option value="${i}">${i.charAt(0).toUpperCase()+i.slice(1)}</option>`).join('');

  let items = [];
  let count = 0;
  for (const [inst, data] of Object.entries(instruments)) {
    for (const tune of (data.tunes || [])) {
      count++;
      items.push({ inst, tune });
    }
  }
  document.getElementById('tune-count').textContent = `${count} tunes`;

  const container = document.getElementById('tune-grid');
  container.innerHTML = items.map(it => `
    <div class="tune-item" data-inst="${it.inst}" style="border-left:3px solid ${INST_COLORS[it.inst]||'#888'}">
      <span class="tune-inst">${INST_BADGES[it.inst]||'🎵'} ${it.inst}</span>
      <span class="tune-name">${it.tune.replace(/_/g,' ')}</span>
      <button class="btn-play-sm" onclick="quickPlay('${it.inst}','${it.tune}')">▶</button>
    </div>
  `).join('');
}

function filterTunes() {
  const sel = document.getElementById('tune-inst-filter').value;
  document.querySelectorAll('.tune-item').forEach(el => {
    el.style.display = (sel === 'all' || el.dataset.inst === sel) ? '' : 'none';
  });
}

async function quickPlay(inst, tune) {
  showToast(`Playing ${tune}…`, 'info');
  const res = await apiFetch('/api/play', 'POST', { instrument: inst, tune });
  if (res.error) { showToast(res.error, 'error'); return; }
  setPlayer('qp-player', res.audio_url);
}

/* ── AI Compose ────────────────────────────────────────────────────── */
function switchAiMode(mode, btn) {
  document.querySelectorAll('#ai-section .tab-btn').forEach(b => b.classList.remove('active'));
  if (btn) btn.classList.add('active');
  document.getElementById('ai-ollama-panel').style.display  = mode === 'ollama'   ? '' : 'none';
  document.getElementById('ai-musicgen-panel').style.display = mode === 'musicgen' ? '' : 'none';
  if (mode === 'musicgen') checkMusicGenHealth();
}

async function checkMusicGenHealth() {
  const res = await apiFetch('/api/musicgen/health');
  const el  = document.getElementById('mg-health');
  if (!el) return;
  if (res.error) {
    el.innerHTML = `<span style="color:var(--accent3)">⚠ ${res.error}</span>`;
    return;
  }
  const ram = res.ram_used_gb ? `RAM ${res.ram_used_gb}/${res.ram_total_gb} GB · ` : '';
  const dev = res.device || 'cpu';
  const mdl = res.loaded ? `${res.model} loaded` : 'model not loaded yet';
  el.innerHTML = `Device: <strong style="color:var(--accent2)">${dev.toUpperCase()}</strong> · ${ram}${mdl}`;
}

async function generateAudio() {
  const prompt = document.getElementById('ai-prompt')?.value?.trim();
  if (!prompt) { showToast('Enter a description first', 'error'); return; }

  const duration  = parseInt(document.getElementById('mg-duration')?.value  || 10);
  const guidance  = parseFloat(document.getElementById('mg-guidance')?.value || 3.0);
  const modelVar  = document.getElementById('mg-model')?.value || 'small';

  const btn = document.getElementById('mg-btn');
  if (btn) btn.textContent = '⏳ Generating…';
  document.getElementById('gen-result').innerHTML =
    `<div class="loading">MusicGen running on ${modelVar} model… (${duration}s audio)</div>`;

  const res = await apiFetch('/api/musicgen', 'POST', {
    prompt, duration, guidance_scale: guidance, model_variant: modelVar,
    mode: _genModes.musicgen,
  });

  if (btn) btn.textContent = '✦ Generate Audio';

  if (res.error) {
    if (res.needs_install) {
      document.getElementById('gen-result').innerHTML = `
        <div class="status-err" style="font-size:0.9rem;line-height:1.6">
          <strong>⚠ MusicGen not installed</strong><br>
          Run this command then restart the server:<br>
          <code style="display:inline-block;margin-top:6px;padding:4px 10px;
            background:rgba(0,0,0,0.3);border-radius:6px;font-size:0.85rem;
            color:var(--accent2);user-select:all">${res.install_cmd}</code>
        </div>`;
    } else {
      setError('gen-result', res.error);
    }
    return;
  }

  document.getElementById('gen-result').innerHTML = `
    <div class="status-ok">
      ✓ Generated ${duration}s audio on <strong>${(res.device||'').toUpperCase()}</strong>
    </div>`;
  setPlayer('gen-player',       res.audio_url);
  setPlayer('orchestra-player', res.audio_url);
  setPlayer('arrangement-player', res.audio_url);
  showToast('Audio generated!', 'success');
}

function appendStyle(word) {
  const el = document.getElementById('ai-prompt');
  if (!el) return;
  const cur = el.value.trim();
  el.value = cur ? `${cur}, ${word.toLowerCase()}` : word;
  el.focus();
}

const _genModes = { ollama: 'add', musicgen: 'new' };
const _genModeHints = {
  ollama: {
    add:     'Adds generated tracks alongside any existing ones.',
    extend:  'AI sees your current instruments and generates parts that complement them.',
    replace: 'Clears all existing tracks and generates a fresh composition.',
  },
  musicgen: {
    new:    'Generates audio independently of current session.',
    mix:    'Mixes generated audio on top of the current orchestra render.',
    append: 'Plays orchestra first, then the generated audio.',
  },
};
function setGenMode(panel, mode, btn) {
  _genModes[panel] = mode;
  const group = document.getElementById(panel === 'ollama' ? 'ollama-mode-group' : 'mg-mode-group');
  group?.querySelectorAll('.gen-mode-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  const hintEl = document.getElementById(panel === 'ollama' ? 'ollama-mode-hint' : 'mg-mode-hint');
  if (hintEl) hintEl.textContent = _genModeHints[panel]?.[mode] || '';
}

async function generateSong() {
  const prompt = document.getElementById('ai-prompt')?.value?.trim();
  if (!prompt) { showToast('Enter a description first', 'error'); return; }

  const checkedInsts = [...document.querySelectorAll('#ai-instruments input:checked')]
    .map(el => el.value);
  const bars  = parseInt(document.getElementById('ai-bars')?.value  || 8);
  const tempo = document.getElementById('ai-tempo')?.value  || 'medium';
  const key   = document.getElementById('ai-key')?.value    || 'auto';

  const btn = document.getElementById('gen-btn');
  if (btn) btn.textContent = '⏳ Composing…';
  document.getElementById('gen-result').innerHTML =
    '<div class="loading">Sending prompt to Ollama llama3.2…</div>';

  const res = await apiFetch('/api/generate', 'POST', {
    prompt, instruments: checkedInsts, duration_bars: bars, tempo, key,
    mode: _genModes.ollama,
  });

  if (btn) btn.textContent = '✦ Generate Song';

  if (res.error) {
    setError('gen-result', res.error);
    return;
  }

  const trackCount = Object.keys(res.tracks || {}).length;
  document.getElementById('gen-result').innerHTML = `
    <div class="status-ok">
      ✓ <strong>${res.description || 'Song generated'}</strong><br>
      <span style="color:var(--text-dim);font-size:12px">
        ${res.bpm} BPM · ${res.key || ''} · ${trackCount} track(s)
      </span>
    </div>`;

  setPlayer('gen-player', res.audio_url);
  if (_genModes.ollama === 'replace') tracks = {};
  Object.assign(tracks, res.tracks || {});
  renderTrackManager();
  await playOrchestra();
  showToast('Song generated!', 'success');
}

/* ── Timeline ─────────────────────────────────────────────────────── */
function initTimeline() {
  const canvas = document.getElementById('arrangement-canvas');
  if (!canvas) return;
  timeline = new Timeline(canvas, {
    onTrackClick:   id => editTrack(id),
    onTrackToggle:  (id, active) => toggleActive(id, active),
    onTrackShift:   async (id, offsetBeats) => {
      await apiFetch(`/api/track/${id}/shift`, 'POST', { offset_beats: offsetBeats });
      refreshTimeline();
    },
    onTrackContext: (id, cx, cy) => showArrangementMenu(id, cx, cy),
  });
  refreshTimeline();
}

function showArrangementMenu(trackId, cx, cy) {
  const menu = document.getElementById('tl-context-menu');
  const d = timeline?.data?.[trackId];
  const label = d?.label || trackId;
  menu.innerHTML = `
    <div class="context-menu-item" onclick="editTrack('${trackId}');closeTlMenu()">
      <span class="ctx-icon">🎹</span>Open Piano Roll
    </div>
    <div class="context-menu-divider"></div>
    <div class="context-menu-item" onclick="tlDuplicateTrack('${trackId}')">
      <span class="ctx-icon">⧉</span>Duplicate Track
    </div>
    <div class="context-menu-item" onclick="tlRepeatPattern('${trackId}')">
      <span class="ctx-icon">↻</span>Repeat Pattern ×2
    </div>
    <div class="context-menu-divider"></div>
    <div class="context-menu-item" onclick="tlClearNotes('${trackId}')" style="color:var(--yellow,#fbbf24)">
      <span class="ctx-icon">⊘</span>Clear Notes
    </div>
    <div class="context-menu-item" onclick="tlDeleteTrack('${trackId}')" style="color:var(--red)">
      <span class="ctx-icon">🗑</span>Delete Track
    </div>
  `;
  // Position so it doesn't overflow
  menu.style.display = 'block';
  menu.style.left = Math.min(cx, window.innerWidth  - 220) + 'px';
  menu.style.top  = Math.min(cy, window.innerHeight - 220) + 'px';
  const close = () => { menu.style.display = 'none'; document.removeEventListener('click', close); };
  setTimeout(() => document.addEventListener('click', close), 10);
}
function closeTlMenu() { document.getElementById('tl-context-menu').style.display = 'none'; }

async function tlDuplicateTrack(id) {
  closeTlMenu();
  const res = await apiFetch(`/api/track/${id}/duplicate`, 'POST');
  if (res.error) { showToast(res.error, 'error'); return; }
  tracks[res.track_id] = res;
  renderTrackManager();
  await refreshTimeline();
  showToast(`Duplicated → ${res.label}`, 'success');
}

async function tlRepeatPattern(id) {
  closeTlMenu();
  const d = timeline?.data?.[id];
  const totalBeats = d?.total_beats || 0;
  if (totalBeats <= 0) { showToast('Track has no notes to repeat', 'info'); return; }
  const targetBars = Math.ceil(totalBeats / 4) * 2;   // double the current length
  const res = await apiFetch(`/api/track/${id}/loop`, 'POST', { bars: targetBars });
  if (res.error) { showToast(res.error, 'error'); return; }
  await refreshTimeline();
  showToast(`Pattern repeated (${res.note_count} notes)`, 'success');
}

async function tlClearNotes(id) {
  closeTlMenu();
  if (!confirm('Clear all notes from this track?')) return;
  const res = await apiFetch(`/api/track/${id}/clear`, 'POST');
  if (res.error) { showToast(res.error, 'error'); return; }
  const tr = await apiFetch('/api/tracks');
  tracks = tr || {};
  renderTrackManager();
  await refreshTimeline();
  showToast('Notes cleared', 'success');
}

async function tlDeleteTrack(id) {
  closeTlMenu();
  if (!confirm('Delete this track?')) return;
  const res = await apiFetch(`/api/tracks/${id}`, 'DELETE');
  if (res.ok) {
    delete tracks[id];
    if (editingTrackId === id) closePianoRoll();
    renderTrackManager();
    refreshTimeline();
    showToast('Track deleted', 'success');
  }
}

/** Push local note changes to the timeline immediately (no server call). */
function syncTimelineFromNotes(trackId, notes) {
  if (!timeline || !tracks[trackId]) return;
  const t = tracks[trackId];
  const maxBeat = notes.reduce((m, n) => Math.max(m, n.start_beat + n.duration_beats), 0);
  const bins = Math.max(1, Math.ceil(maxBeat) + 1);
  const density = new Array(bins).fill(0);
  for (const n of notes) {
    if (!n.is_rest && n.pitch_hz > 0) {
      const b = Math.floor(n.start_beat);
      if (b >= 0 && b < bins) density[b]++;
    }
  }
  timeline.updateTrack(trackId, {
    total_beats: maxBeat,
    note_count:  notes.length,
    density,
  });
}

async function refreshTimeline() {
  if (!timeline) return;
  const d = await apiFetch('/api/arrangement');
  if (d && typeof d === 'object' && Object.keys(d).length > 0) timeline.setData(d.tracks || d);
  // Re-bind to whichever player has audio, preferring arrangement-player
  const aud = document.querySelector('#arrangement-player audio')
           || document.querySelector('#orchestra-player audio');
  if (aud) {
    const bpm = parseInt(document.getElementById('master-bpm')?.value || 120);
    timeline.bindAudio(aud, bpm);
  }
}

/* ── Keyboard Shortcuts ────────────────────────────────────────────── */
document.addEventListener('keydown', e => {
  // Don't intercept when typing in input/textarea
  if (['INPUT','TEXTAREA','SELECT'].includes(e.target.tagName)) return;

  if (e.key === ' ') { e.preventDefault(); playOrchestra(); }
  if (e.key === 'Escape') closePianoRoll();
  if (e.key === 'Delete' || e.key === 'Backspace') { if (pianoRoll) { e.preventDefault(); pianoRoll.deleteSelected(); } }
  if ((e.metaKey || e.ctrlKey) && e.key === 'z' && !e.shiftKey) {
    e.preventDefault();
    if (pianoRoll) pianoRoll.undo(); else undoTrack();
  }
  if ((e.metaKey || e.ctrlKey) && e.key === 'z' && e.shiftKey) {
    e.preventDefault();
    if (pianoRoll) pianoRoll.redo(); else redoTrack();
  }
  if ((e.metaKey || e.ctrlKey) && e.key === 's') {
    e.preventDefault();
    if (editingTrackId) saveNotesOnly();
    else { const name = `auto_${Date.now()}`; apiFetch('/api/clips','POST',{name}); showToast(`Auto-saved: ${name}`,'success'); }
  }
});
