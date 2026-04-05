import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';

import { MobileInvitePage } from './mobile-chat/MobileInvitePage';
import { MobileRoomCreatePage } from './mobile-chat/MobileRoomCreatePage';
import { MobileRoomPage } from './mobile-chat/MobileRoomPage';

function RoutedApp() {
  return (
    <Routes>
      <Route path="/" element={<Navigate to="/rooms/new" replace />} />
      <Route path="/rooms/new" element={<MobileRoomCreatePage />} />
      <Route path="/rooms/:roomId" element={<MobileRoomPage />} />
      <Route path="/invite/:code" element={<MobileInvitePage />} />
    </Routes>
  );
}

export function App() {
  return (
    <BrowserRouter>
      <RoutedApp />
    </BrowserRouter>
  );
}
