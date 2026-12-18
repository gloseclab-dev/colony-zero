/* Local-only acceptance instrumentation. Load before the production bundle. */
(() => {
  const contexts = new WeakSet();
  const canvases = new WeakSet();
  const logs = [];
  let created = 0, lost = 0, lostWhileConnected = 0, restored = 0, draws = 0;
  let panel, output, stationary, moving, sample = null, results = [];
  const record = (kind, value) => {
    if (logs.length < 50) logs.push({
      kind, message: String(value).replace(/(bearer\s+|(?:api[_-]?key|token)=)[^\s&]+/gi, '$1[redacted]').slice(0, 240),
    });
    update();
  };
  for (const level of ['warn', 'error']) {
    const original = console[level];
    console[level] = function (...args) {
      record(level, args.map((arg) => arg instanceof Error ? arg.name + ': ' + arg.message : String(arg)).join(' '));
      return Reflect.apply(original, this, args);
    };
  }
  window.addEventListener('error', (e) => record('window.error', e.message));
  window.addEventListener('unhandledrejection', (e) => record('unhandledrejection', e.reason?.name ?? 'unknown'));
  const getContext = HTMLCanvasElement.prototype.getContext;
  HTMLCanvasElement.prototype.getContext = function (...args) {
    const context = Reflect.apply(getContext, this, args);
    if (context && (args[0] === 'webgl2' || args[0] === 'webgl' || args[0] === 'experimental-webgl')) {
      if (!contexts.has(context)) { contexts.add(context); created++; }
      if (!canvases.has(this)) {
        canvases.add(this);
        this.addEventListener('webglcontextlost', () => {
          lost++;
          if (this.isConnected) lostWhileConnected++;
          update();
        });
        this.addEventListener('webglcontextrestored', () => { restored++; update(); });
      }
      update();
    }
    return context;
  };
  for (const name of ['drawArrays', 'drawElements', 'drawArraysInstanced', 'drawElementsInstanced']) {
    const original = WebGL2RenderingContext.prototype[name];
    if (!original) continue;
    WebGL2RenderingContext.prototype[name] = function (...args) {
      draws++;
      return Reflect.apply(original, this, args);
    };
  }
  function update() {
    if (!output) return;
    output.textContent = JSON.stringify({ contextsCreated: created, contextLosses: lost,
      contextLossesWhileConnected: lostWhileConnected,
      contextRestores: restored, warningsAndErrors: logs, samples: results }, null, 2);
  }
  function clickButton(label) {
    const button = [...document.querySelectorAll('button')].find((b) => b.textContent.trim() === label);
    if (button && !button.disabled) { button.click(); return true; }
    return false;
  }
  function start(mode) {
    if (sample) return;
    if (!clickButton('Measure rendering')) { record('harness', 'Open 3D LAB before sampling.'); return; }
    sample = { mode, start: performance.now(), lastFrame: null, previousDraws: draws,
      frames: 0, intervals: [], secondFrames: [], secondStart: performance.now(), secondCount: 0,
      nextMove: 0, focus: false, visibilityAtStart: document.visibilityState, hiddenFrames: 0 };
    stationary.disabled = moving.disabled = true;
  }
  function tick(now) {
    if (sample) {
      if (document.visibilityState !== 'visible') sample.hiddenFrames++;
      // The lab's own diagnostic keeps its demand-rendered scene active for 3 seconds.
      // Restart it during this bounded 10-second sample.
      clickButton('Measure rendering');
      if (sample.mode === 'moving' && now >= sample.nextMove) {
        clickButton(sample.focus ? 'Reset camera' : 'Focus hub');
        sample.focus = !sample.focus;
        sample.nextMove = now + 1100;
      }
      if (draws !== sample.previousDraws) {
        sample.frames++; sample.secondCount++;
        if (sample.lastFrame !== null) sample.intervals.push(now - sample.lastFrame);
        sample.lastFrame = now;
        sample.previousDraws = draws;
      }
      if (now - sample.secondStart >= 1000) {
        sample.secondFrames.push(sample.secondCount * 1000 / (now - sample.secondStart));
        sample.secondStart = now; sample.secondCount = 0;
      }
      if (now - sample.start >= 10000) {
        const times = sample.intervals.slice().sort((a, b) => a - b);
        const elapsed = now - sample.start;
        results.push({ mode: sample.mode, durationMs: Math.round(elapsed),
          visibilityAtStart: sample.visibilityAtStart, hiddenFrames: sample.hiddenFrames,
          renderedFps: +(sample.frames * 1000 / elapsed).toFixed(1),
          minOneSecondFps: sample.secondFrames.length ? +Math.min(...sample.secondFrames).toFixed(1) : null,
          p95FrameMs: times.length ? +times[Math.floor((times.length - 1) * 0.95)].toFixed(2) : null,
          canvas: [...document.querySelectorAll('canvas')].map((c) => ({
            width: c.width, height: c.height, cssWidth: c.clientWidth, cssHeight: c.clientHeight,
          })), devicePixelRatio: window.devicePixelRatio });
        sample = null; stationary.disabled = moving.disabled = false;
        clickButton('Reset camera'); update();
      }
    }
    requestAnimationFrame(tick);
  }
  window.addEventListener('DOMContentLoaded', () => {
    panel = document.createElement('details');
    panel.style.cssText = 'position:fixed;right:8px;bottom:8px;z-index:10000;background:#0b1824;color:#cde8ef;border:1px solid #468293;padding:8px;font:12px monospace;max-width:360px;max-height:45vh;overflow:auto';
    const title = document.createElement('summary'); title.textContent = 'Acceptance diagnostics'; panel.append(title);
    stationary = document.createElement('button'); stationary.textContent = '10s stationary';
    moving = document.createElement('button'); moving.textContent = '10s camera movement';
    stationary.onclick = () => start('stationary'); moving.onclick = () => start('moving');
    output = document.createElement('pre'); output.style.whiteSpace = 'pre-wrap';
    panel.append(stationary, moving, output); document.body.append(panel); update();
    requestAnimationFrame(tick);
  });
})();
