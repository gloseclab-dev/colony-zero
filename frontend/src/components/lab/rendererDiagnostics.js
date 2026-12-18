/** Preserve the actual renderer exception while distinguishing initialization from scene errors. */
export class RendererInitializationError extends Error {
  constructor(cause) {
    super('WebGL renderer initialization failed', { cause });
    this.name = 'RendererInitializationError';
  }
}

export function createWithRendererDiagnostics(createRenderer) {
  try {
    return createRenderer();
  } catch (cause) {
    throw new RendererInitializationError(cause);
  }
}

export function rendererFailureDetail(error) {
  const cause = error instanceof Error ? error.cause : undefined;
  if (cause instanceof Error) return (cause.name + ': ' + cause.message).slice(0, 240);
  return 'The renderer did not provide an exception message.';
}
