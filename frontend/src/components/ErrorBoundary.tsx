import React from 'react';
import { AlertTriangle, RotateCcw } from 'lucide-react';

interface ErrorBoundaryState {
  hasError: boolean;
  message: string;
}

export class ErrorBoundary extends React.Component<
  { children: React.ReactNode },
  ErrorBoundaryState
> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false, message: '' };
  }

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return {
      hasError: true,
      message: error?.message || 'Unexpected rendering error.',
    };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="error-boundary-box" role="alert">
          <AlertTriangle size={20} />
          <div>
            <h3>Unable to display section</h3>
            <p>{this.state.message}</p>
          </div>
          <button
            type="button"
            className="btn-reset-boundary"
            onClick={() => this.setState({ hasError: false, message: '' })}
          >
            <RotateCcw size={14} />
            <span>Retry</span>
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}
