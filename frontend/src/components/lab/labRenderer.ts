import { WebGLRenderer, type WebGLRendererParameters } from 'three';
import { createWithRendererDiagnostics } from './rendererDiagnostics.js';

// Let Fiber own the one canvas and its renderer lifetime. A separate probe
// allocates a second GPU context and can disagree with actual initialization.
export function createLabRenderer(options: WebGLRendererParameters) {
  return createWithRendererDiagnostics(() => new WebGLRenderer({
    ...options, antialias: false, powerPreference: 'low-power',
  }));
}
