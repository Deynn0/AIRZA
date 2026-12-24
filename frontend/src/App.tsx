import { useCallback, useEffect, useState } from 'react';
import { AuthProvider } from './context/AuthContext';
import { CopilotProvider } from './context/CopilotContext';
import { LocationProvider } from './context/LocationContext';
import { ThemeProvider } from './context/ThemeContext';
import { AppShell } from './layouts/AppShell';
import { LandingPage } from './pages/LandingPage';
import { DashboardPage } from './pages/DashboardPage';
import { LocationExplorerPage } from './pages/LocationExplorerPage';
import { CurrentAirQualityPage } from './pages/CurrentAirQualityPage';
import { MonitoringStationsPage } from './pages/MonitoringStationsPage';
import { HistoricalAnalysisPage } from './pages/HistoricalAnalysisPage';
import { ForecastsPage } from './pages/ForecastsPage';
import { AnomalyDetectionPage } from './pages/AnomalyDetectionPage';
import { IndoorSimulatorPage } from './pages/IndoorSimulatorPage';
import { PersonalExposurePage } from './pages/PersonalExposurePage';
import { HouseholdIntelligencePage } from './pages/HouseholdIntelligencePage';
import { ImpactTrackerPage } from './pages/ImpactTrackerPage';
import { CopilotPage } from './pages/CopilotPage';
import { AuthPage } from './pages/AuthPage';
import { ProfilePage } from './pages/ProfilePage';
import { SettingsPage } from './pages/SettingsPage';
import { ErrorBoundary } from './components/ErrorBoundary';
import { FloatingCopilot } from './components/copilot/FloatingCopilot';
import { StarfieldCanvas } from './components/space/StarfieldCanvas';
import './styles/app.css';
import './styles/space.css';

export type AppRoute =
  | '/'
  | '/dashboard'
  | '/explore'
  | '/air-quality'
  | '/stations'
  | '/history'
  | '/forecast'
  | '/anomalies'
  | '/indoor'
  | '/exposure'
  | '/household'
  | '/impact'
  | '/copilot'
  | '/profile'
  | '/settings'
  | '/auth';

const VALID_ROUTES = new Set<AppRoute>([
  '/',
  '/dashboard',
  '/explore',
  '/air-quality',
  '/stations',
  '/history',
  '/forecast',
  '/anomalies',
  '/indoor',
  '/exposure',
  '/household',
  '/impact',
  '/copilot',
  '/profile',
  '/settings',
  '/auth',
]);

function readPathRoute(): AppRoute {
  const path = window.location.pathname as AppRoute;
  return VALID_ROUTES.has(path) ? path : '/';
}

export function App() {
  const [route, setRoute] = useState<AppRoute>(readPathRoute);

  const navigate = useCallback((next: AppRoute) => {
    if (window.location.pathname !== next) {
      window.history.pushState(null, '', next);
    }
    setRoute(next);
    window.scrollTo({ top: 0, behavior: 'auto' });
  }, []);

  useEffect(() => {
    const onPopState = () => setRoute(readPathRoute());
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);

  const renderWorkspacePage = () => {
    switch (route) {
      case '/dashboard':
        return <DashboardPage onNavigate={navigate} />;
      case '/explore':
        return <LocationExplorerPage onNavigate={navigate} />;
      case '/air-quality':
        return <CurrentAirQualityPage />;
      case '/stations':
        return <MonitoringStationsPage onNavigate={navigate} />;
      case '/history':
        return <HistoricalAnalysisPage />;
      case '/forecast':
        return <ForecastsPage />;
      case '/anomalies':
        return <AnomalyDetectionPage />;
      case '/indoor':
        return <IndoorSimulatorPage />;
      case '/exposure':
        return <PersonalExposurePage />;
      case '/household':
        return <HouseholdIntelligencePage />;
      case '/impact':
        return <ImpactTrackerPage />;
      case '/copilot':
        return <CopilotPage />;
      case '/profile':
        return <ProfilePage onNavigate={navigate} />;
      case '/settings':
        return <SettingsPage />;
      case '/auth':
        return <AuthPage onNavigate={navigate} />;
      default:
        return <DashboardPage onNavigate={navigate} />;
    }
  };

  return (
    <ThemeProvider>
      <AuthProvider>
        <LocationProvider>
          <CopilotProvider>
            <ErrorBoundary>
              <StarfieldCanvas />
              {route === '/' ? (
                <LandingPage onNavigate={navigate} />
              ) : (
                <AppShell activeRoute={route} onNavigate={navigate}>
                  {renderWorkspacePage()}
                </AppShell>
              )}
              {route !== '/copilot' && (
                <FloatingCopilot onExpand={() => navigate('/copilot')} />
              )}
            </ErrorBoundary>
          </CopilotProvider>
        </LocationProvider>
      </AuthProvider>
    </ThemeProvider>
  );
}

export default App;
