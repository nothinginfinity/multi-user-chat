import { HashRouter, Navigate, Route, Routes } from 'react-router-dom';

import { MobileInvitePage } from './mobile-chat/MobileInvitePage';
import { MobileRoomCreatePage } from './mobile-chat/MobileRoomCreatePage';
import { MobileRoomPage } from './mobile-chat/MobileRoomPage';

function RootEntry() {
  if (typeof window !== 'undefined') {
    const searchParams = new URLSearchParams(window.location.search);
    const inviteCode = searchParams.get('invite');
    const roomId = searchParams.get('room_id');
    const participantToken = searchParams.get('participant_token');
    if (roomId && participantToken) {
      sessionStorage.setItem(`mobile-room-token:${roomId}`, participantToken);
      return <Navigate to={`/rooms/${roomId}`} replace />;
    }
    if (inviteCode) {
      return <MobileInvitePage codeOverride={inviteCode} />;
    }

    const directPath = window.location.pathname;
    if (directPath.startsWith('/invite/')) {
      const codeFromPath = directPath.replace('/invite/', '').trim();
      if (codeFromPath) {
        return <MobileInvitePage codeOverride={decodeURIComponent(codeFromPath)} />;
      }
    }
    if (directPath.startsWith('/rooms/')) {
      return <Navigate to={directPath} replace />;
    }
  }

  return <Navigate to="/rooms/new" replace />;
}

function RoutedApp() {
  return (
    <Routes>
      <Route path="/" element={<RootEntry />} />
      <Route path="/rooms/new" element={<MobileRoomCreatePage />} />
      <Route path="/rooms/:roomId" element={<MobileRoomPage />} />
      <Route path="/invite/:code" element={<MobileInvitePage />} />
    </Routes>
  );
}

export function App() {
  return (
    <HashRouter>
      <RoutedApp />
    </HashRouter>
  );
}
