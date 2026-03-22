/**
 * timeline.js — Arrangement / timeline view.
 *
 * Features:
 *  - Note-density heatmap per track
 *  - Moving playhead line driven by audio playback
 *  - Drag tracks left/right to reposition their start beat
 *  - Click label to toggle active, click lane to open piano roll
 *
 * Usage:
 *   const tl = new Timeline(canvas, { onTrackClick, onTrackToggle, onTrackShift });
 *   tl.setData(arrangementData);   // from GET /api/arrangement
 *   tl.bindAudio(audioEl, bpm);    // starts playhead tracking
 */

const INST_COLORS_TL = {
  piano: '#ffffff', violin: '#fbbf24', cello: '#f59e0b',
  flute: '#67e8f9', saxophone: '#c084fc', trumpet: '#f87171',
  guitar: '#86efac', bass: '#4ade80', drums: '#93c5fd',
};

function _hexToRgb(hex) {
  return [
    parseInt(hex.slice(1, 3), 16),
    parseInt(hex.slice(3, 5), 16),
    parseInt(hex.slice(5, 7), 16),
  ];
}

class Timeline {
  constructor(canvas, options = {}) {
    this.canvas     = canvas;
    this.ctx        = canvas.getContext('2d');
    this.labelWidth = 160;
    this.laneHeight = 42;
    this.rulerH     = 24;
    this.scrollX    = 0;
    this.beatWidth  = 4;
    this.zoomFactor = 1.0;

    this.data  = {};   // { tid: { label, instrument_type, is_active, total_beats, density, offset_beats } }
    this.order = [];

    this.onTrackClick   = options.onTrackClick   || null;
    this.onTrackToggle  = options.onTrackToggle  || null;
    this.onTrackShift   = options.onTrackShift   || null;   // (tid, newOffsetBeat) → void
    this.onTrackContext = options.onTrackContext  || null;   // (tid, clientX, clientY) → void

    // Playhead
    this._playheadBeat  = -1;
    this._playheadAudio = null;
    this._playheadBpm   = 120;
    this._rafId         = null;

    // Drag state for repositioning clips
    this._drag = null;   // { tid, startX, origOffset, ghost }
    this._lastWasDrag = false;  // suppress click after a drag

    this._setupResize();
    this._setupEvents();
  }

  // ── Public ─────────────────────────────────────────────────────────────────

  setData(arrangement) {
    this.data  = arrangement;
    this.order = Object.keys(arrangement);
    this._resize();
    this.render();
  }

  updateActive(tid, active) {
    if (this.data[tid]) { this.data[tid].is_active = active; this.render(); }
  }

  /** Partially update one track (e.g. after a local note edit) and re-render. */
  updateTrack(tid, partial) {
    if (!this.data[tid]) {
      this.data[tid] = partial;
      if (!this.order.includes(tid)) this.order.push(tid);
      this._resize();
    } else {
      Object.assign(this.data[tid], partial);
    }
    this.render();
  }

  /** Attach an <audio> element so the playhead tracks playback automatically. */
  bindAudio(audioEl, bpm) {
    this._unbindAudio();
    this._playheadAudio = audioEl;
    this._playheadBpm   = bpm || 120;
    this._boundPlay   = () => this._startRaf();
    this._boundPause  = () => this._stopRaf();
    this._boundEnded  = () => { this._stopRaf(); this.stopPlayhead(); };
    audioEl.addEventListener('play',   this._boundPlay);
    audioEl.addEventListener('pause',  this._boundPause);
    audioEl.addEventListener('ended',  this._boundEnded);
  }

  _startRaf() {
    if (this._rafId) return;
    const tick = () => {
      if (!this._playheadAudio || this._playheadAudio.paused) {
        this._rafId = null;
        return;
      }
      const seconds = this._playheadAudio.currentTime;
      this._playheadBeat = seconds * (this._playheadBpm / 60);
      this.render();

      // Auto-scroll to keep playhead visible
      const px = this._beatToX(this._playheadBeat);
      const W  = this.canvas.width;
      if (px > W - 40) {
        const maxScroll = Math.max(0, this.maxBeats * this.beatWidth - (W - this.labelWidth));
        this.scrollX = Math.min(maxScroll, this.scrollX + (W - this.labelWidth) * 0.5);
      }
      if (px < this.labelWidth + 20 && this.scrollX > 0) {
        this.scrollX = Math.max(0, this.scrollX - (W - this.labelWidth) * 0.5);
      }
      this._rafId = requestAnimationFrame(tick);
    };
    this._rafId = requestAnimationFrame(tick);
  }

  _stopRaf() {
    if (this._rafId) { cancelAnimationFrame(this._rafId); this._rafId = null; }
  }

  _unbindAudio() {
    if (this._playheadAudio) {
      this._stopRaf();
      this._playheadAudio.removeEventListener('play',   this._boundPlay);
      this._playheadAudio.removeEventListener('pause',  this._boundPause);
      this._playheadAudio.removeEventListener('ended',  this._boundEnded);
      this._playheadAudio = null;
    }
  }

  stopPlayhead() {
    this._playheadBeat = -1;
    this.render();
  }

  /** Manually set playhead position (call from external code if needed). */
  setPlayhead(beat) {
    this._playheadBeat = beat;
    this.render();
  }

  // ── Geometry ───────────────────────────────────────────────────────────────

  get maxBeats() {
    if (!this.order.length) return 32;
    // total_beats already reflects absolute note positions (offset baked in)
    return Math.max(32, ...this.order.map(t => this.data[t]?.total_beats || 0));
  }

  _resize() {
    const parent = this.canvas.parentElement;
    this.canvas.width  = parent ? parent.clientWidth : 800;
    this.canvas.height = this.rulerH + this.order.length * this.laneHeight;
    const avail = this.canvas.width - this.labelWidth;
    this.beatWidth = Math.max(1, (avail / this.maxBeats) * this.zoomFactor);
  }

  setZoom(factor) {
    this.zoomFactor = Math.max(0.25, Math.min(8, parseFloat(factor)));
    this._resize();
    this.render();
  }

  _beatToX(beat) { return this.labelWidth + beat * this.beatWidth - this.scrollX; }
  _xToBeat(x)   { return (x - this.labelWidth + this.scrollX) / this.beatWidth; }
  _yToRow(y)     { return Math.floor((y - this.rulerH) / this.laneHeight); }

  // ── Events ──────────────────────────────────────────────────────────────────

  _setupResize() {
    const ro = new ResizeObserver(() => { this._resize(); this.render(); });
    ro.observe(this.canvas.parentElement);
  }

  _setupEvents() {
    this.canvas.addEventListener('mousedown',   e => this._onMouseDown(e));
    this.canvas.addEventListener('mousemove',   e => this._onMouseMove(e));
    this.canvas.addEventListener('mouseup',     e => this._onMouseUp(e));
    this.canvas.addEventListener('mouseleave',  e => this._onMouseLeave(e));
    this.canvas.addEventListener('click',       e => this._onClick(e));
    this.canvas.addEventListener('contextmenu', e => this._onContextMenu(e));
    this.canvas.addEventListener('wheel',       e => this._onWheel(e), { passive: false });
  }

  _canvasPos(e) {
    const r = this.canvas.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  }

  _onMouseDown(e) {
    const { x, y } = this._canvasPos(e);
    if (x <= this.labelWidth) return;    // not in lane area
    const row = this._yToRow(y);
    const tid = this.order[row];
    if (!tid) return;
    e.preventDefault();
    this._drag = {
      tid,
      startX:     x,
      origOffset: this.data[tid]?.offset_beats || 0,
      moved:      false,
    };
    this.canvas.style.cursor = 'grabbing';
  }

  _onMouseMove(e) {
    const { x, y } = this._canvasPos(e);

    if (this._drag) {
      const deltaX    = x - this._drag.startX;
      const deltaBeat = deltaX / this.beatWidth;
      const newOffset = Math.max(0, this._drag.origOffset + deltaBeat);
      if (Math.abs(deltaX) > 3) this._drag.moved = true;
      this._drag.ghostOffset = newOffset;
      this.render();
      return;
    }

    const row = this._yToRow(y);
    const inLane = (row >= 0 && row < this.order.length);
    if (x > this.labelWidth && inLane) {
      this.canvas.style.cursor = 'grab';
    } else if (inLane) {
      this.canvas.style.cursor = 'pointer';
    } else {
      this.canvas.style.cursor = 'default';
    }
  }

  _onMouseUp(e) {
    if (!this._drag) return;
    const { tid, moved, ghostOffset, origOffset } = this._drag;
    this._lastWasDrag = moved;
    this._drag = null;
    this.canvas.style.cursor = 'default';

    if (moved && ghostOffset !== undefined && Math.abs(ghostOffset - origOffset) > 0.1) {
      const snapped = Math.round(ghostOffset);   // snap to whole beats
      if (this.data[tid]) this.data[tid].offset_beats = snapped;
      if (this.onTrackShift) this.onTrackShift(tid, snapped);
    }
    this.render();
  }

  _onMouseLeave() {
    if (this._drag) {
      this._drag = null;
      this.canvas.style.cursor = 'default';
      this.render();
    }
  }

  _onClick(e) {
    // Suppress click after a drag
    if (this._lastWasDrag) { this._lastWasDrag = false; return; }
    const { x, y } = this._canvasPos(e);
    const row = this._yToRow(y);
    const tid = this.order[row];
    if (!tid) return;

    if (x < this.labelWidth) {
      if (this.onTrackToggle) this.onTrackToggle(tid, !this.data[tid].is_active);
    } else {
      const beat = this._xToBeat(x);
      if (this.onTrackClick) this.onTrackClick(tid, Math.max(0, beat));
    }
  }

  _onContextMenu(e) {
    e.preventDefault();
    const { x, y } = this._canvasPos(e);
    const row = this._yToRow(y);
    const tid = this.order[row];
    if (!tid) return;
    if (this.onTrackContext) this.onTrackContext(tid, e.clientX, e.clientY);
  }

  _onWheel(e) {
    e.preventDefault();
    const delta    = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
    const maxScroll = Math.max(0, this.maxBeats * this.beatWidth - (this.canvas.width - this.labelWidth));
    this.scrollX = Math.max(0, Math.min(maxScroll, this.scrollX + delta));
    this.render();
  }

  // ── Render ──────────────────────────────────────────────────────────────────

  render() {
    const ctx = this.ctx;
    const W   = this.canvas.width;
    const H   = this.canvas.height;

    ctx.clearRect(0, 0, W, H);
    ctx.fillStyle = '#0f0f14';
    ctx.fillRect(0, 0, W, H);

    this._drawRuler(ctx, W);

    this.order.forEach((tid, i) => {
      const d          = this.data[tid];
      const y          = this.rulerH + i * this.laneHeight;
      const isDrag     = this._drag?.tid === tid;
      const origOffset = d?.offset_beats ?? 0;
      const ghostOff   = isDrag ? (this._drag.ghostOffset ?? origOffset) : origOffset;
      // displayDelta shifts the density preview during drag; 0 at rest
      const displayDelta = ghostOff - origOffset;
      this._drawLane(ctx, d, y, W, ghostOff, displayDelta, isDrag);
    });

    // Label panel (on top so it covers any overflowing lane content)
    ctx.fillStyle = '#12121b';
    ctx.fillRect(0, this.rulerH, this.labelWidth - 1, H - this.rulerH);

    this.order.forEach((tid, i) => {
      const d = this.data[tid];
      const y = this.rulerH + i * this.laneHeight;
      this._drawLabel(ctx, tid, d, y);
    });

    // Separator
    ctx.fillStyle = '#252535';
    ctx.fillRect(this.labelWidth - 1, 0, 1, H);

    // Playhead
    if (this._playheadBeat >= 0) {
      const px = this._beatToX(this._playheadBeat);
      if (px >= this.labelWidth && px <= W) {
        // Glow
        ctx.save();
        ctx.strokeStyle = 'rgba(92,231,200,0.25)';
        ctx.lineWidth   = 5;
        ctx.beginPath(); ctx.moveTo(px, 0); ctx.lineTo(px, H); ctx.stroke();
        // Main line
        ctx.strokeStyle = '#5ce7c8';
        ctx.lineWidth   = 1.5;
        ctx.beginPath(); ctx.moveTo(px, 0); ctx.lineTo(px, H); ctx.stroke();
        // Arrow head at top
        ctx.fillStyle = '#5ce7c8';
        ctx.beginPath();
        ctx.moveTo(px - 5, 0);
        ctx.lineTo(px + 5, 0);
        ctx.lineTo(px, 9);
        ctx.closePath();
        ctx.fill();
        ctx.restore();
      }
    }
  }

  _drawRuler(ctx, W) {
    ctx.fillStyle = '#0d0d14';
    ctx.fillRect(0, 0, W, this.rulerH);

    const startBeat = Math.max(0, Math.floor(this.scrollX / this.beatWidth / 4) * 4);
    const endBeat   = startBeat + Math.ceil((W - this.labelWidth) / this.beatWidth) + 8;

    for (let beat = startBeat; beat <= endBeat; beat++) {
      const x     = this._beatToX(beat);
      if (x < this.labelWidth || x > W) continue;
      const isBar = beat % 4 === 0;

      if (isBar) {
        ctx.strokeStyle = '#2a2a3a';
        ctx.lineWidth   = 0.5;
        ctx.beginPath();
        ctx.moveTo(x, 0);
        ctx.lineTo(x, this.rulerH);
        ctx.stroke();

        const bar = Math.floor(beat / 4) + 1;
        ctx.fillStyle = '#7c6df0';
        ctx.font = '500 10px Inter, sans-serif';
        ctx.fillText(`${bar}`, x + 3, 14);
        ctx.fillStyle = '#2e2e50';
        ctx.font = '9px Inter, sans-serif';
        ctx.fillText(`b${beat}`, x + 3, 22);
      } else if (this.beatWidth >= 8) {
        // Show individual beat ticks when zoomed in
        ctx.strokeStyle = '#1e1e2e';
        ctx.lineWidth   = 0.5;
        ctx.beginPath();
        ctx.moveTo(x, this.rulerH - 5);
        ctx.lineTo(x, this.rulerH);
        ctx.stroke();
      }
    }
  }

  _drawLane(ctx, d, y, W, blankUntil, displayDelta, isDragging) {
    if (!d) return;
    const active  = d.is_active;
    const color   = INST_COLORS_TL[d.instrument_type] || '#7c7c9c';
    const density = d.density || [];
    const isEmpty = d.note_count === 0;
    const maxD    = Math.max(1, ...density);
    const alpha   = isDragging ? 0.5 : 1.0;

    // Lane background with subtle gradient
    const laneGrad = ctx.createLinearGradient(this.labelWidth, y, this.labelWidth, y + this.laneHeight);
    laneGrad.addColorStop(0, active ? '#14141f' : '#0f0f16');
    laneGrad.addColorStop(1, active ? '#111118' : '#0d0d14');
    ctx.fillStyle = laneGrad;
    ctx.fillRect(this.labelWidth, y, W - this.labelWidth, this.laneHeight - 1);

    // Blank space before clip starts (uses blankUntil which is ghostOffset during drag)
    if (blankUntil > 0) {
      const blankEnd = this._beatToX(blankUntil);
      if (blankEnd > this.labelWidth) {
        ctx.fillStyle = '#0b0b12';
        ctx.fillRect(this.labelWidth, y + 1, Math.min(blankEnd - this.labelWidth, W - this.labelWidth), this.laneHeight - 2);
        // Dashed clip boundary
        ctx.strokeStyle = '#333355';
        ctx.lineWidth   = 1;
        ctx.setLineDash([3, 3]);
        ctx.beginPath();
        ctx.moveTo(Math.max(this.labelWidth, blankEnd), y);
        ctx.lineTo(Math.max(this.labelWidth, blankEnd), y + this.laneHeight - 1);
        ctx.stroke();
        ctx.setLineDash([]);
      }
    }

    // Empty lane indicator
    if (isEmpty) {
      const [r, g, b] = _hexToRgb(color);
      ctx.fillStyle = `rgba(${r},${g},${b},0.07)`;
      ctx.fillRect(this.labelWidth + 4, y + 4, W - this.labelWidth - 8, this.laneHeight - 9);
      ctx.strokeStyle = `rgba(${r},${g},${b},0.18)`;
      ctx.lineWidth = 1;
      ctx.setLineDash([4, 4]);
      ctx.strokeRect(this.labelWidth + 4, y + 4, W - this.labelWidth - 8, this.laneHeight - 9);
      ctx.setLineDash([]);
      ctx.fillStyle = `rgba(${r},${g},${b},0.35)`;
      ctx.font = '10px Inter, sans-serif';
      ctx.fillText('empty — click to add notes', this.labelWidth + 12, y + this.laneHeight / 2 + 4);
      ctx.fillRect(this.labelWidth, y + this.laneHeight - 1, W - this.labelWidth, 1);
      return;
    }

    // Note density heatmap — density is indexed by absolute start_beat.
    // displayDelta is 0 at rest; non-zero only during drag preview.
    const [r, g, b] = _hexToRgb(color);
    ctx.globalAlpha = alpha;
    for (let beat = 0; beat < density.length; beat++) {
      const count = density[beat];
      if (count === 0) continue;
      const x = this._beatToX(beat + displayDelta);
      if (x + this.beatWidth < this.labelWidth || x > W) continue;

      const intensity = Math.min(1, count / maxD);
      const a = (active ? 1 : 0.35) * (0.25 + intensity * 0.75);
      ctx.fillStyle = `rgba(${r},${g},${b},${a})`;
      const cx = Math.max(this.labelWidth, x);
      const cw = Math.min(this.beatWidth, W - cx);
      ctx.fillRect(cx, y + 3, cw, this.laneHeight - 7);
    }
    ctx.globalAlpha = 1.0;

    // Lane bottom border
    ctx.fillStyle = '#1e1e2c';
    ctx.fillRect(this.labelWidth, y + this.laneHeight - 1, W - this.labelWidth, 1);
  }

  _drawLabel(ctx, tid, d, y) {
    if (!d) return;
    const active = d.is_active;
    const color  = INST_COLORS_TL[d.instrument_type] || '#aaa';
    const cy     = y + this.laneHeight / 2;

    // Active dot
    ctx.beginPath();
    ctx.arc(10, cy, 5, 0, Math.PI * 2);
    ctx.fillStyle = active ? color : '#303040';
    ctx.fill();

    // Track name
    ctx.fillStyle = active ? '#e0e0f2' : '#505060';
    ctx.font      = `${active ? '600 ' : ''}11px Inter, sans-serif`;
    ctx.fillText((d.label || tid).slice(0, 16), 22, cy + 4);

    // Note count + beats (right side of label area)
    const nc     = (d.note_count || 0) + 'n';
    const beats  = Math.round((d.total_beats || 0));
    const offset = Math.round((d.offset_beats || 0));
    ctx.fillStyle = '#404060';
    ctx.font = '500 9px JetBrains Mono, monospace';
    ctx.fillText(nc, this.labelWidth - 38, cy);
    ctx.fillStyle = '#2e2e48';
    ctx.font = '9px JetBrains Mono, monospace';
    const beatLabel = offset > 0 ? `@${offset}b` : `${beats}b`;
    ctx.fillText(beatLabel, this.labelWidth - 38, cy + 11);
  }
}
