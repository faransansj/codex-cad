"use client";

import { Component, ReactNode } from "react";

type Props = {
  children: ReactNode;
  fallbackTitle?: string;
  fallbackMessage?: string;
};

type State = {
  error: Error | null;
};

export default class ClientErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  render() {
    if (this.state.error) {
      return (
        <div className="viewer-fallback" role="alert">
          <strong>{this.props.fallbackTitle ?? "3D viewer error"}</strong>
          <p>{this.props.fallbackMessage ?? this.state.error.message}</p>
          <p>Try using the generated PNG renders or download the STL file.</p>
        </div>
      );
    }

    return this.props.children;
  }
}
