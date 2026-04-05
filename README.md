# multi-user-chat

Standalone extraction of the mobile multi-user LLM room work from `lawyers_and_dragons`.

Current scope:
- mobile-first shared rooms
- invite links and participant tokens
- file-backed room persistence
- websocket timeline sync
- per-room provider/model selection
- org-level provider key storage for bring-your-own-model testing

## Repo Layout

- `backend/` FastAPI app
- `frontend/` Vite + React app

## Backend

```bash
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python -m uvicorn main:app --host 0.0.0.0 --port 8000
```

## Frontend

```bash
cd frontend
npm install
VITE_API_URL=http://127.0.0.1:8000 npm run dev -- --host 0.0.0.0 --port 3001
```

## Routes

- `/rooms/new`
- `/rooms/:roomId`
- `/invite/:code`

## API

- `POST /api/v1/mobile-rooms`
- `GET /api/v1/mobile-rooms/{room_id}`
- `GET /api/v1/mobile-rooms/{room_id}/timeline`
- `POST /api/v1/mobile-rooms/{room_id}/invites`
- `POST /api/v1/mobile-rooms/invites/{invite_code}/accept`
- `PUT /api/v1/mobile-rooms/{room_id}/llm-config`
- `GET /api/v1/llm-providers/`
- `GET /api/v1/llm-providers/org/default/available`
- `POST /api/v1/llm-providers/org/default/{provider}`

## Notes

- provider keys are stored locally in `backend/data/llm_keys/default.json`
- room state is stored locally in `backend/data/mobile_rooms.json`
- LLM replies are not wired yet; this repo currently covers room sync and model selection
