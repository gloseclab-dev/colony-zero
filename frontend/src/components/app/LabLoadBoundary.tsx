import { Component, type ReactNode } from 'react';

export class LabLoadBoundary extends Component<{ children: ReactNode; onBack: () => void }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    if (this.state.failed) return <section className="panel startup-panel" role="alert">
      <h2>3D laboratory could not load</h2>
      <p>The 2D dashboard is still available.</p>
      <button type="button" onClick={this.props.onBack}>Return to 2D dashboard</button>
    </section>;
    return this.props.children;
  }
}
