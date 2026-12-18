/* Local production-bundle acceptance instrumentation. Never included in the app build. */
(() => {
  let draws = 0, triangles = 0, losses = 0, activeLosses = 0, contexts = 0;
  const known = new WeakSet();
  const getContext = HTMLCanvasElement.prototype.getContext;
  HTMLCanvasElement.prototype.getContext = function (...args) {
    const gl = Reflect.apply(getContext, this, args);
    if (gl && args[0] === 'webgl2' && !known.has(gl)) {
      known.add(gl); contexts++;
      this.addEventListener('webglcontextlost', () => { losses++; if (this.isConnected) activeLosses++; });
    }
    return gl;
  };
  for (const [name, countIndex, instanceIndex] of [
    ['drawArrays', 2, -1], ['drawElements', 1, -1],
    ['drawArraysInstanced', 2, 3], ['drawElementsInstanced', 1, 4],
  ]) {
    const original = WebGL2RenderingContext.prototype[name];
    if (!original) continue;
    WebGL2RenderingContext.prototype[name] = function (...args) {
      draws++;
      if (args[0] === this.TRIANGLES) triangles += Math.floor(args[countIndex] / 3) * (instanceIndex < 0 ? 1 : args[instanceIndex]);
      return Reflect.apply(original, this, args);
    };
  }
  let sample = null, output, startButton;
  const results = [];
  const button = (text) => [...document.querySelectorAll('button')].find((b) => b.textContent.trim() === text);
  function start(moving) {
    if (sample || !button('Measure rendering')) return;
    const character = document.querySelector('.lab-quality input[type=checkbox]');
    const quality = document.querySelector('.lab-quality select')?.value;
    sample = { moving, characters: !!character?.checked, quality, start: performance.now(), last: null,
      intervals: [], hidden: 0, draws, triangles, losses, activeLosses, frames: 0, nextMove: 0, focus: false };
    startButton.disabled = true;
    button('Moving 120s').disabled = true;
  }
  function tick(now) {
    if (sample) {
      if (document.visibilityState !== 'visible') sample.hidden++;
      const measure = button('Measure rendering');
      if (measure && !measure.disabled) measure.click();
      if (sample.moving && now >= sample.nextMove) {
        button(sample.focus ? 'Reset camera' : 'Focus hub')?.click();
        sample.focus = !sample.focus; sample.nextMove = now + 1500;
      }
      if (draws > sample.draws && draws !== sample.lastDraws) {
        sample.frames++;
        if (sample.last !== null) sample.intervals.push(now - sample.last);
        sample.last = now; sample.lastDraws = draws;
      }
      if (now - sample.start >= 120000) {
        const times = sample.intervals.sort((a, b) => a - b);
        const elapsed = now - sample.start;
        results.push({ characters: sample.characters, quality: sample.quality,
          mode: sample.moving ? 'moving' : 'stationary', durationMs: Math.round(elapsed),
          fps: +(sample.frames * 1000 / elapsed).toFixed(2),
          p50FrameMs: times.length ? +times[Math.floor((times.length - 1) * .5)].toFixed(2) : null,
          p95FrameMs: times.length ? +times[Math.floor((times.length - 1) * .95)].toFixed(2) : null,
          averageDrawCalls: +( (draws - sample.draws) / Math.max(1, sample.frames)).toFixed(2),
          averageTriangles: +( (triangles - sample.triangles) / Math.max(1, sample.frames)).toFixed(0),
          contextLosses: losses - sample.losses, connectedLosses: activeLosses - sample.activeLosses,
          hiddenFrames: sample.hidden, contexts, canvas: [...document.querySelectorAll('canvas')].map(c => [c.width, c.height]) });
        sample = null; startButton.disabled = false; button('Moving 120s').disabled = false;
        button('Reset camera')?.click(); output.textContent = JSON.stringify(results, null, 2);
      }
    }
    requestAnimationFrame(tick);
  }
  window.addEventListener('DOMContentLoaded', () => {
    const panel = document.createElement('details');
    panel.style.cssText = 'position:fixed;right:8px;bottom:8px;z-index:10000;background:#0b1824;color:#cde8ef;border:1px solid #468293;padding:8px;font:12px monospace;max-width:360px;max-height:45vh;overflow:auto';
    const summary = document.createElement('summary'); summary.textContent = 'Character benchmark';
    startButton = document.createElement('button'); startButton.textContent = 'Stationary 120s'; startButton.onclick = () => start(false);
    const moving = document.createElement('button'); moving.textContent = 'Moving 120s'; moving.onclick = () => start(true);
    output = document.createElement('pre'); output.style.whiteSpace = 'pre-wrap';
    panel.append(summary, startButton, moving, output); document.body.append(panel);
    requestAnimationFrame(tick);
  });
})();
