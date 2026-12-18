export type RenderTiming = {
  fps: number; medianMs: number | null; p95Ms: number | null; durationMs: number;
  foreground: boolean; visible: boolean; samples: number;
  maxFrameMs: number | null; longFrames: number;
};

/** Bounded frame intervals. Focus and visibility are checked throughout the sample. */
export class FrameTiming {
  private start: number;
  private last: number;
  private frames = 0;
  private intervals: number[] = [];
  private foreground = true;
  private visible = true;
  constructor(now: number) { this.start = now; this.last = now; }
  elapsed(now: number) { return now - this.start; }
  markUnfocused() { this.foreground = false; }
  markHidden() { this.visible = false; }
  add(now: number, focused: boolean, visible: boolean) {
    if (this.frames > 0 && this.intervals.length < 30000) this.intervals.push(now - this.last);
    this.last = now;
    this.frames++;
    this.foreground &&= focused;
    this.visible &&= visible;
  }
  result(): RenderTiming {
    const durationMs = this.last - this.start;
    const sorted = this.intervals.slice().sort((a, b) => a - b);
    const percentile = (p: number) => sorted.length ? sorted[Math.floor((sorted.length - 1) * p)] : null;
    return { fps: durationMs > 0 ? (this.frames - 1) * 1000 / durationMs : 0,
      medianMs: percentile(0.5), p95Ms: percentile(0.95), durationMs,
      foreground: this.foreground, visible: this.visible, samples: this.frames,
      maxFrameMs: sorted.length ? sorted[sorted.length - 1] : null,
      longFrames: sorted.filter((ms) => ms > 250).length };
  }
}
