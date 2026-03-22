/**
 * piano_roll.js — Canvas-based piano roll editor.
 *
 * Usage:
 *   const roll = new PianoRoll(canvasEl, { onChange, onSelect });
 *   roll.setNotes([{pitch_hz, duration_beats, velocity, start_beat, is_rest}]);
 *   roll.getNotes();  // returns current notes array
 */

// Polyfill roundRect for older browsers
if (!CanvasRenderingContext2D.prototype.roundRect) {
  CanvasRenderingContext2D.prototype.roundRect = function (x, y, w, h, r) {
    r = Math.min(r, w / 2, h / 2);
    this.beginPath();
    this.moveTo(x + r, y);
    this.lineTo(x + w - r, y);
    this.arcTo(x + w, y, x + w, y + r, r);
    this.lineTo(x + w, y + h - r);
    this.arcTo(x + w, y + h, x + w - r, y + h, r);
    this.lineTo(x + r, y + h);
    this.arcTo(x, y + h, x, y + h - r, r);
    this.lineTo(x, y + r);
    this.arcTo(x, y, x + r, y, r);
    this.closePath();
  };
}

class PianoRoll {
  constructor(canvas, options = {}) {
    this.canvas = canvas;
    this.ctx    = canvas.getContext('2d');

    // Range & geometry
    this.minMidi    = options.minMidi    ?? 36;   // C2
    this.maxMidi    = options.maxMidi    ?? 96;   // C7
    this.noteHeight = options.noteHeight ?? 12;
    this.beatWidth  = options.beatWidth  ?? 56;
    this.quantize   = options.quantize   ?? 0.5;
    this.totalBeats = options.totalBeats ?? 16;
    this.keyWidth   = 48;

    // State
    this.notes        = [];
    this.selectedIdx  = null;
    this.scrollX      = 0;
    this.scrollY      = 0;
    this._dragging    = null;
    this._resizeEdge  = false;   // true when hovering resize zone

    // Local undo/redo history
    this._history = [];
    this._future  = [];

    // Default velocity for newly placed notes (speed multiplier; 1.0 = normal)
    this.defaultVelocity = options.defaultVelocity ?? 1.0;
    // Default volume for newly placed notes (loudness; 1.0 = full)
    this.defaultVolume = options.defaultVolume ?? 1.0;

    // Callbacks
    this.onChange = options.onChange || null;
    this.onSelect = options.onSelect || null;
    this.onDirty  = options.onDirty  || null;

    this._initScroll();
    this._setupEvents();
    this._setupResize();
    this.render();
  }

  // ── Geometry helpers ─────────────────────────────────────────────────────

  get numRows()    { return this.maxMidi - this.minMidi + 1; }
  get rollHeight() { return this.numRows * this.noteHeight; }
  get rollWidth()  { return this.totalBeats * this.beatWidth; }

  _midiToHz(midi)    { return 440 * Math.pow(2, (midi - 69) / 12); }
  _hzToMidi(hz)      { return hz > 0 ? Math.round(69 + 12 * Math.log2(hz / 440)) : -1; }
  _isBlackKey(midi)  { return [1,3,6,8,10].includes(midi % 12); }

  _midiToName(midi) {
    const names = ['C','C#','D','D#','E','F','F#','G','G#','A','A#','B'];
    return names[midi % 12] + (Math.floor(midi / 12) - 1);
  }

  _nameToMidi(s) {
    const m = s.trim().match(/^([A-Ga-g])([#b]?)(\d+)$/);
    if (m) {
      const base = {'C':0,'D':2,'E':4,'F':5,'G':7,'A':9,'B':11}[m[1].toUpperCase()];
      const acc  = m[2] === '#' ? 1 : m[2] === 'b' ? -1 : 0;
      return 12 * (parseInt(m[3]) + 1) + base + acc;
    }
    const n = parseInt(s);
    return !isNaN(n) && n >= 0 && n <= 127 ? n : null;
  }

  _beatToX(beat) { return this.keyWidth + beat * this.beatWidth - this.scrollX; }
  _midiToY(midi) { return (this.maxMidi - midi) * this.noteHeight - this.scrollY; }

  _xToBeat(x) {
    return (x - this.keyWidth + this.scrollX) / this.beatWidth;
  }
  _yToMidi(y) {
    return this.maxMidi - Math.floor((y + this.scrollY) / this.noteHeight);
  }

  _snapBeat(beat) {
    return Math.max(0, Math.round(beat / this.quantize) * this.quantize);
  }

  _noteAtCanvas(cx, cy) {
    const beat = this._xToBeat(cx);
    const midi = this._yToMidi(cy);
    for (let i = this.notes.length - 1; i >= 0; i--) {
      const n = this.notes[i];
      const nMidi = this._hzToMidi(n.pitch_hz);
      if (nMidi === midi && beat >= n.start_beat && beat < n.start_beat + n.duration_beats) {
        return i;
      }
    }
    return -1;
  }

  _isResizeZone(cx, noteIdx) {
    const n = this.notes[noteIdx];
    const endX = this._beatToX(n.start_beat + n.duration_beats);
    return endX - cx < 8;
  }

  // ── Setup ─────────────────────────────────────────────────────────────────

  _initScroll() {
    // Center on C4 (MIDI 60)
    const c4y = (this.maxMidi - 60) * this.noteHeight;
    const visH = Math.min(this.rollHeight, 400);
    this.scrollY = Math.max(0, c4y - visH / 2);
  }

  _setupResize() {
    const ro = new ResizeObserver(() => {
      this.canvas.width = this.canvas.parentElement.clientWidth || 800;
      this.render();
    });
    ro.observe(this.canvas.parentElement);
    this.canvas.width  = this.canvas.parentElement.clientWidth || 800;
    this.canvas.height = Math.min(this.rollHeight, 420);
  }

  _setupEvents() {
    this.canvas.addEventListener('mousedown',    e => this._onDown(e));
    this.canvas.addEventListener('mousemove',    e => this._onMove(e));
    this.canvas.addEventListener('mouseup',      e => this._onUp(e));
    this.canvas.addEventListener('mouseleave',   e => this._onUp(e));
    this.canvas.addEventListener('contextmenu',  e => { e.preventDefault(); this._onRightClick(e); });
    this.canvas.addEventListener('wheel',        e => this._onWheel(e), { passive: false });
  }

  _canvasPos(e) {
    const r = this.canvas.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  }

  // ── Events ────────────────────────────────────────────────────────────────

  _onDown(e) {
    if (e.button !== 0) return;
    const { x, y } = this._canvasPos(e);
    if (x < this.keyWidth) return;  // piano keys

    const idx = this._noteAtCanvas(x, y);
    if (idx >= 0) {
      this.selectedIdx = idx;
      const n = this.notes[idx];
      if (this._isResizeZone(x, idx)) {
        this._dragging = { type: 'resize', idx, origDur: n.duration_beats, startX: x };
      } else {
        this._dragging = {
          type: 'move', idx,
          origBeat: n.start_beat, origMidi: this._hzToMidi(n.pitch_hz),
          startX: x, startY: y,
        };
      }
      this.render();
      if (this.onSelect) this.onSelect(this.notes[idx], idx);
    } else {
      // Add note
      this._pushHistory();
      const snapBeat = this._snapBeat(this._xToBeat(x));
      const midi     = this._yToMidi(y);
      if (midi < this.minMidi || midi > this.maxMidi) return;
      const note = {
        pitch_hz:       this._midiToHz(midi),
        duration_beats: this.quantize,
        velocity:       this.defaultVelocity,
        volume:         this.defaultVolume ?? 1.0,
        start_beat:     snapBeat,
        is_rest:        false,
        raw_input:      this._midiToName(midi),
      };
      this.notes.push(note);
      this.selectedIdx = this.notes.length - 1;
      this._dragging = { type: 'resize', idx: this.selectedIdx, origDur: this.quantize, startX: x };
      this.render();
      if (this.onSelect) this.onSelect(note, this.selectedIdx);
      if (this.onChange) this.onChange(this.getNotes());
      if (this.onDirty) this.onDirty();
    }
  }

  _onMove(e) {
    const { x, y } = this._canvasPos(e);

    // Cursor hint
    if (!this._dragging && x >= this.keyWidth) {
      const idx = this._noteAtCanvas(x, y);
      this.canvas.style.cursor = idx >= 0 && this._isResizeZone(x, idx) ? 'ew-resize' : 'crosshair';
    }

    if (!this._dragging) return;
    const d = this._dragging;

    if (d.type === 'resize') {
      const rawBeat = this._xToBeat(x);
      const endBeat = Math.max(d.origDur > 0 ? this.notes[d.idx].start_beat + this.quantize : this.quantize,
                               this._snapBeat(rawBeat));
      this.notes[d.idx].duration_beats = Math.max(this.quantize, endBeat - this.notes[d.idx].start_beat);
      this.render();
    } else if (d.type === 'move') {
      const dBeat = (x - d.startX) / this.beatWidth;
      const dRow  = Math.round((y - d.startY) / this.noteHeight);
      const newBeat = Math.max(0, this._snapBeat(d.origBeat + dBeat));
      const newMidi = Math.max(this.minMidi, Math.min(this.maxMidi, d.origMidi - dRow));
      this.notes[d.idx].start_beat = newBeat;
      this.notes[d.idx].pitch_hz   = this._midiToHz(newMidi);
      this.notes[d.idx].raw_input  = this._midiToName(newMidi);
      this.render();
    }
  }

  _onUp(e) {
    if (this._dragging) {
      this._pushHistory();
      this._dragging = null;
      if (this.onChange) this.onChange(this.getNotes());
      if (this.onDirty) this.onDirty();
    }
  }

  _onRightClick(e) {
    const { x, y } = this._canvasPos(e);
    const idx = this._noteAtCanvas(x, y);
    if (idx >= 0) {
      this._pushHistory();
      this.notes.splice(idx, 1);
      if (this.selectedIdx === idx) this.selectedIdx = null;
      else if (this.selectedIdx > idx) this.selectedIdx--;
      this.render();
      if (this.onChange) this.onChange(this.getNotes());
      if (this.onSelect) this.onSelect(null, null);
    }
  }

  _onWheel(e) {
    e.preventDefault();
    if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) {
      this.scrollX = Math.max(0, this.scrollX + (e.deltaX || e.deltaY));
    } else {
      const maxScrollY = Math.max(0, this.rollHeight - this.canvas.height);
      this.scrollY = Math.max(0, Math.min(maxScrollY, this.scrollY + e.deltaY));
    }
    this.render();
  }

  // ── Render ────────────────────────────────────────────────────────────────

  render() {
    const ctx = this.ctx;
    const W   = this.canvas.width;
    const H   = this.canvas.height;

    ctx.clearRect(0, 0, W, H);
    ctx.fillStyle = '#0f0f14';
    ctx.fillRect(0, 0, W, H);

    this._drawGrid(ctx, W, H);
    this._drawNotes(ctx, W, H);
    this._drawPianoKeys(ctx, H);
    this._drawBeatRuler(ctx, W);
  }

  _drawGrid(ctx, W, H) {
    const startMidi = Math.max(this.minMidi, this._yToMidi(H + this.noteHeight));
    const endMidi   = Math.min(this.maxMidi, this._yToMidi(-this.noteHeight));

    for (let midi = startMidi; midi <= endMidi; midi++) {
      const y = this._midiToY(midi);
      if (y + this.noteHeight < 0 || y > H) continue;
      ctx.fillStyle = this._isBlackKey(midi) ? '#11111a' : '#14141f';
      ctx.fillRect(this.keyWidth, y, W - this.keyWidth, this.noteHeight);
      if (midi % 12 === 0) {  // C note — slightly brighter
        ctx.fillStyle = 'rgba(124,109,240,0.06)';
        ctx.fillRect(this.keyWidth, y, W - this.keyWidth, this.noteHeight);
      }
    }

    // Horizontal lines at C boundaries
    for (let midi = this.minMidi; midi <= this.maxMidi + 1; midi++) {
      if (midi % 12 === 0) {
        const y = this._midiToY(midi) + this.noteHeight;
        ctx.strokeStyle = '#252535';
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(this.keyWidth, y);
        ctx.lineTo(W, y);
        ctx.stroke();
      }
    }

    // Vertical beat/bar lines
    const startBeat = Math.floor(this.scrollX / this.beatWidth);
    const endBeat   = Math.ceil((this.scrollX + W - this.keyWidth) / this.beatWidth) + 1;

    for (let beat = startBeat; beat <= Math.min(endBeat, this.totalBeats); beat++) {
      const x = this._beatToX(beat);
      if (x < this.keyWidth || x > W) continue;
      const isBar = beat % 4 === 0;
      ctx.strokeStyle = isBar ? '#2a2a3e' : '#1c1c2a';
      ctx.lineWidth   = isBar ? 1.5 : 0.5;
      ctx.beginPath();
      ctx.moveTo(x, 16);
      ctx.lineTo(x, H);
      ctx.stroke();
    }

    // Quantize sub-lines
    if (this.quantize < 1) {
      for (let beat = startBeat; beat < Math.min(endBeat, this.totalBeats); beat++) {
        for (let q = this.quantize; q < 1; q += this.quantize) {
          const x = this._beatToX(beat + q);
          if (x < this.keyWidth || x > W) continue;
          ctx.strokeStyle = '#181828';
          ctx.lineWidth   = 0.5;
          ctx.beginPath();
          ctx.moveTo(x, 16);
          ctx.lineTo(x, H);
          ctx.stroke();
        }
      }
    }
  }

  _drawBeatRuler(ctx, W) {
    ctx.fillStyle = '#12121a';
    ctx.fillRect(this.keyWidth, 0, W - this.keyWidth, 18);

    const startBeat = Math.floor(this.scrollX / this.beatWidth);
    const endBeat   = Math.ceil((this.scrollX + W - this.keyWidth) / this.beatWidth) + 1;

    for (let beat = startBeat; beat <= Math.min(endBeat, this.totalBeats); beat++) {
      const x = this._beatToX(beat);
      if (x < this.keyWidth || x > W) continue;
      if (beat % 4 === 0) {
        ctx.fillStyle = '#7c6df0';
        ctx.font = '500 10px Inter, sans-serif';
        ctx.fillText(`${beat}`, x + 3, 13);
      } else {
        ctx.fillStyle = '#2e2e44';
        ctx.fillRect(x, 14, 1, 4);
      }
    }

    ctx.fillStyle = 'rgba(124,109,240,0.2)';
    ctx.fillRect(this.keyWidth, 17, W - this.keyWidth, 1);
  }

  _drawNotes(ctx, W, H) {
    for (let i = 0; i < this.notes.length; i++) {
      const n    = this.notes[i];
      const midi = this._hzToMidi(n.pitch_hz);
      if (midi < this.minMidi || midi > this.maxMidi) continue;

      const x = this._beatToX(n.start_beat);
      const y = this._midiToY(midi);
      const w = Math.max(4, n.duration_beats * this.beatWidth - 1);
      const h = this.noteHeight - 2;

      if (x + w < this.keyWidth || x > W) continue;
      if (y + h < 0 || y > H) continue;

      const isSel = i === this.selectedIdx;

      const cx = Math.max(x, this.keyWidth);
      const cw = Math.min(w - (cx - x), W - cx);
      if (cw <= 0) continue;

      // Note opacity reflects loudness (volume), not speed (velocity)
      const alpha = n.is_rest ? 0.3 : (0.35 + (n.volume ?? 1.0) * 0.65);

      if (isSel) {
        // Glow for selected note
        ctx.shadowColor = '#c084fc';
        ctx.shadowBlur = 10;
      }

      // Note body — gradient fill
      if (n.is_rest) {
        ctx.fillStyle = `rgba(42,42,58,${alpha})`;
      } else {
        const grad = ctx.createLinearGradient(cx, y, cx, y + h);
        if (isSel) {
          grad.addColorStop(0, `rgba(192,132,252,${alpha})`);
          grad.addColorStop(1, `rgba(155,125,255,${alpha})`);
        } else {
          grad.addColorStop(0, `rgba(124,109,240,${alpha})`);
          grad.addColorStop(1, `rgba(100,85,200,${alpha})`);
        }
        ctx.fillStyle = grad;
      }
      ctx.beginPath();
      ctx.roundRect(cx, y + 1, cw, h, 3);
      ctx.fill();

      ctx.shadowColor = 'transparent';
      ctx.shadowBlur = 0;

      // Resize handle (right edge)
      if (cw > 10) {
        ctx.fillStyle = isSel ? 'rgba(224,176,255,0.6)' : 'rgba(155,139,224,0.4)';
        ctx.beginPath();
        ctx.roundRect(cx + cw - 4, y + 2, 4, h - 2, 2);
        ctx.fill();
      }

      // Label
      if (cw > 24) {
        ctx.fillStyle = isSel ? '#fff' : 'rgba(255,255,255,0.85)';
        ctx.font = `500 ${Math.min(10, this.noteHeight - 3)}px Inter, sans-serif`;
        ctx.fillText(this._midiToName(midi), cx + 4, y + h - 1);
      }
    }
  }

  _drawPianoKeys(ctx, H) {
    // Piano key background
    ctx.fillStyle = '#0e0e16';
    ctx.fillRect(0, 0, this.keyWidth, H);
    // White keys
    for (let midi = this.minMidi; midi <= this.maxMidi; midi++) {
      const y = this._midiToY(midi);
      if (y + this.noteHeight < 0 || y > H) continue;
      if (!this._isBlackKey(midi)) {
        ctx.fillStyle = midi % 12 === 0 ? '#2a2a40' : '#222234';
        ctx.fillRect(0, y, this.keyWidth - 1, this.noteHeight - 1);
        if (midi % 12 === 0) {
          ctx.fillStyle = '#7c6df0';
          ctx.font = '500 9px Inter, sans-serif';
          ctx.fillText(this._midiToName(midi), 3, y + this.noteHeight - 3);
        }
      }
    }
    // Black keys on top
    for (let midi = this.minMidi; midi <= this.maxMidi; midi++) {
      const y = this._midiToY(midi);
      if (y + this.noteHeight < 0 || y > H) continue;
      if (this._isBlackKey(midi)) {
        const grad = ctx.createLinearGradient(0, y, Math.floor(this.keyWidth * 0.65), y);
        grad.addColorStop(0, '#0a0a14');
        grad.addColorStop(1, '#131320');
        ctx.fillStyle = grad;
        ctx.fillRect(0, y, Math.floor(this.keyWidth * 0.65), this.noteHeight - 1);
      }
    }
    // Separator line with accent
    const sepGrad = ctx.createLinearGradient(this.keyWidth - 1, 0, this.keyWidth - 1, H);
    sepGrad.addColorStop(0, 'rgba(124,109,240,0.3)');
    sepGrad.addColorStop(0.5, 'rgba(124,109,240,0.1)');
    sepGrad.addColorStop(1, 'rgba(124,109,240,0.3)');
    ctx.fillStyle = sepGrad;
    ctx.fillRect(this.keyWidth - 1, 0, 1, H);
  }

  // ── Undo / Redo ───────────────────────────────────────────────────────────

  _pushHistory() {
    this._history.push(this.notes.map(n => ({ ...n })));
    this._future = [];
    if (this._history.length > 50) this._history.shift();
  }

  undo() {
    if (!this._history.length) return;
    this._future.push(this.notes.map(n => ({ ...n })));
    this.notes = this._history.pop();
    this.selectedIdx = null;
    this.render();
    if (this.onSelect) this.onSelect(null, null);
    if (this.onDirty) this.onDirty();
  }

  redo() {
    if (!this._future.length) return;
    this._history.push(this.notes.map(n => ({ ...n })));
    this.notes = this._future.pop();
    this.selectedIdx = null;
    this.render();
    if (this.onSelect) this.onSelect(null, null);
    if (this.onDirty) this.onDirty();
  }

  // ── Public API ────────────────────────────────────────────────────────────

  setNotes(notes) {
    this.notes = notes.map(n => ({ ...n }));
    this.selectedIdx = null;
    this.render();
  }

  getNotes() {
    return this.notes.map(n => ({ ...n }));
  }

  getSelectedNote() {
    return this.selectedIdx !== null ? this.notes[this.selectedIdx] : null;
  }

  updateSelectedNote(fields) {
    if (this.selectedIdx === null) return;
    this._pushHistory();
    // Support both 'pitch_name' and 'noteName' (from new app.js)
    const pitchName = fields.pitch_name || fields.noteName;
    if (pitchName) {
      const midi = this._nameToMidi(pitchName);
      if (midi !== null) {
        this.notes[this.selectedIdx].pitch_hz  = this._midiToHz(midi);
        this.notes[this.selectedIdx].raw_input = this._midiToName(midi);
      }
    }
    const dur = fields.duration_beats !== undefined ? fields.duration_beats : fields.duration;
    if (dur !== undefined)
      this.notes[this.selectedIdx].duration_beats = Math.max(this.quantize, dur);
    if (fields.velocity !== undefined)
      this.notes[this.selectedIdx].velocity = Math.max(0.05, Math.min(8, fields.velocity));
    if (fields.volume !== undefined)
      this.notes[this.selectedIdx].volume = Math.max(0, Math.min(1, fields.volume));
    if (fields.start_beat !== undefined)
      this.notes[this.selectedIdx].start_beat = Math.max(0, fields.start_beat);
    this.render();
    if (this.onChange) this.onChange(this.getNotes());
    if (this.onDirty) this.onDirty();
  }

  deleteSelected() {
    if (this.selectedIdx === null) return;
    this._pushHistory();
    this.notes.splice(this.selectedIdx, 1);
    this.selectedIdx = null;
    this.render();
    if (this.onChange) this.onChange(this.getNotes());
    if (this.onSelect) this.onSelect(null, null);
    if (this.onDirty) this.onDirty();
  }
  deleteSelectedNote() { this.deleteSelected(); }  // backward compat

  clear() {
    this.notes = [];
    this.selectedIdx = null;
    this.render();
    if (this.onChange) this.onChange([]);
    if (this.onSelect) this.onSelect(null, null);
  }

  setQuantize(q)   { this.quantize   = q; this.render(); }
  setGridSize(q)         { this.setQuantize(q); }  // alias for new UI
  setSnap(on)            { /* snap is always on for now */ }
  setDefaultVelocity(v)  { this.defaultVelocity = Math.max(0.05, Math.min(8, parseFloat(v))); }
  setDefaultVolume(v)    { this.defaultVolume = Math.max(0, Math.min(1, parseFloat(v))); }
  setTotalBeats(b) { this.totalBeats = b; this.render(); }
  setBeatWidth(w)  { this.beatWidth  = w; this.render(); }

  setRange(minMidi, maxMidi) {
    this.minMidi = Math.max(0,   minMidi);
    this.maxMidi = Math.min(127, maxMidi);
    this.canvas.height = Math.min(this.rollHeight, 420);
    this._initScroll();
    this.render();
  }
}
