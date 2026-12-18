export class RendererInitializationError extends Error {
  constructor(cause: unknown);
}
export function createWithRendererDiagnostics<T>(createRenderer: () => T): T;
export function rendererFailureDetail(error: RendererInitializationError): string;
