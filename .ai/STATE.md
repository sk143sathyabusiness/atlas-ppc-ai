# Current state

Updated: 2026-12-10 · branch `main`

## Active task
- Department Support Ticket System with optional deadline, higher-official tagging, and automatic `supportatlasppc@gmail.com` Gmail SMTP support.

## Completed
- `backend/src/settings.py` & `backend/.env.example`: auto-configures `smtp.gmail.com:587` (`STARTTLS=True`) and `supportatlasppc@gmail.com` whenever `SMTP_PASSWORD` / `GMAIL_APP_PASSWORD` / `MAIL_APP_PASSWORD` / `APP_PASSWORD` is set; added `DEPARTMENT_EMAILS` mapping.
- `backend/src/services/mailer.py`: added `cc` support for emailing tagged higher officials on the same ticket thread.
- `backend/sql/schema.sql`: added `public.support_tickets` and `public.support_ticket_events`.
- `backend/src/schemas.py`, `backend/src/services/tickets.py`, `backend/src/routers/tickets.py`, `backend/src/app.py`: added `/api/tickets/meta`, `/api/tickets`, `/api/tickets/{id}/events`, `/api/tickets/{id}/tag`, and `/api/tickets/{id}/transition`.
- `frontend/src/pages/Tickets.tsx`, `App.tsx`, `Layout.tsx`, `types.ts`, `client.ts`, `hooks.ts`: added `/tickets` ("Support tickets") with With/Without deadline toggle, higher-official tagging, and ticket history drawer.

## Verification
- `compileall` on `backend/src`: PASS.
- `settings.py` Gmail SMTP auto-config check: PASS.
- `npm run build` (`tsc -b && vite build`) in `frontend/`: PASS.

## Next
- Put your Gmail App Password in `.env` (and Render env vars) as `GMAIL_APP_PASSWORD` or `SMTP_PASSWORD`.
- Run the new `support_tickets` / `support_ticket_events` DDL in `backend/sql/schema.sql` in the Supabase SQL Editor.
