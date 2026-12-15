# Computer Point Intelligence

Computer Point Intelligence is a responsive React/Vite business dashboard backed by a FastAPI API and SQLAlchemy database. It includes role-based administrator, manager, worker, and customer access; repair and work-request workflows; financial records; inventory; and customer operations. No hosting project was changed or deployed during this work.

## Local development

Requirements: Node.js 20+ and Python 3.12+.

From the project root, start the frontend in one VS Code terminal:

```powershell
npm.cmd install
npm.cmd run dev -- --host 127.0.0.1 --port 5173
```

Start the API in a second terminal:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python -m app.bootstrap_admin
python run_dev.py
```

`run_dev.py` uses pure Python SQLAlchemy modules for Windows systems where Application Control blocks compiled extensions. Keep `backend/.env` private and do not overwrite a configured local environment. Local SQLite is for development only. Schema setup is through Alembic; the API does not create tables automatically.

The local API listens on `127.0.0.1:8001` by default. The Vite development proxy targets that port; set `VITE_API_PROXY_TARGET` in the root `.env` only when using a different local API port. The production API base is configured separately with `VITE_API_URL`.

`LOCAL_DEV_AUTH` defaults to `false`. For an intentionally isolated local-only session without credentials, set `LOCAL_DEV_AUTH=true` only with `APP_ENV=development`, and use the loopback API address. The server rejects this setting in production. Normal use should sign in with an administrator or worker account.

## Authentication and roles

- First-time administrator: run `python -m app.bootstrap_admin` from `backend/`; it prompts for the email and password interactively. The application source does not seed default credentials. This machine's ignored local SQLite database currently has the requested demonstration accounts for admin, manager, worker, and customer. These accounts are local demonstrations only; do not copy their weak passwords to a hosted environment.
- Existing admin: continue using the account already in the database. If the password needs resetting, use `python -m app.reset_admin_password`; it prompts directly in the terminal.
- Worker accounts: sign in as an administrator, open **Team**, and create a worker with a unique password of at least 12 characters. Share that password through a secure channel and rotate it outside this interface if exposed.
- Public registration creates customer accounts only. Backend role checks protect every route; the frontend navigation is not the security boundary.

| Role | Access |
| --- | --- |
| Administrator | Full financial, operational, team, audit, and settings access. |
| Manager | Operational management, customer and repair records, worker provisioning, inventory, documents, requests, and operational activity. Financial reports and system settings are administrator-only. |
| Worker | Assigned requests, repairs, printing and form-filling jobs, including status updates, private work notes, linked job documents, and parts usage for assigned repairs. |
| Customer | Own profile, repair/printing/form-filling timelines, linked document access, and private messages with business staff. CRM search, transactions, and other customers' records are denied. |

## Work request flow

1. An administrator or manager opens **Requests**, creates a request, selects priority and due date, optionally links customer/order IDs, and assigns a worker.
2. Assignment creates a timeline entry and an in-app notification for the worker.
3. The assigned worker signs in and opens **My Requests**. The worker can accept, start, request information, block with a reason, or complete with a note. The server validates every transition.
4. Status changes and comments are added to the request timeline and notify the requester. Reassignment is recorded and notifies both the previous and new worker.

## Database, migrations, and backups

For local development, `backend/.env` uses SQLite. For a hosted deployment, set `DATABASE_URL` to the managed PostgreSQL connection string and use a restricted application database role. Apply migrations before starting the API:

```powershell
cd backend
python -m alembic upgrade head
```

Migrations `0007_manager_role_policies` through `0014_repair_tracking_and_reports` add role-scoped PostgreSQL policies, business settings and repair parts usage, order idempotency, supplier purchasing, inventory-linked order lines/returns, printing/form-filling service details and pricing, supplier PO approval metadata, private customer communication, and unique repair tracking tokens with completion reports. Earlier revisions add the financial ledger, customer repair timeline, requests, notifications, and assignment history. Revisions `0010` through `0014` were applied to this machine's local SQLite database after verified backups and candidate-copy migrations; hosted databases were not changed. The Phase 6 migration 0014 backup is `backend/.local-backups/computer_point_pre_0014_20261215.sqlite`; its candidate test copy is `backend/work/computer_point_candidate_0014_20261215.sqlite`. Phase 5 backups are retained at `backend/.local-backups/computer_point_pre_0012_service_workflows_20261210_025358.sqlite` and `backend/.local-backups/computer_point_candidate_0012_service_workflows_retry2.sqlite`. Phase 6 customer-message backups are `backend/.local-backups/computer_point_pre_0013_customer_messages_20261210_150249.sqlite` and `backend/.local-backups/computer_point_candidate_0013_customer_messages_20261210_150249.sqlite`. Downgrades retain workflow, purchasing, messaging, tracking tokens, and completion reports. Do not use `downgrade base` on a database with user data.

Printing and form-filling reuse customer orders, status history, worker assignments, private linked documents and the payment ledger. Printing charges use the selected active pricing rule multiplied by pages and copies; form-filling charges use the selected service rate. Supplier purchase orders require manager/admin approval before stock receipt. Partial and final receipts use unique references to prevent duplicate stock movements. Supplier invoices track outstanding payables separately from paid expense transactions.

Customers can open **Repair timeline → Messages with the admin team** to send private account messages. Administrators and managers receive an in-app notification and can read/reply under **Customer insights → Customer messages**. Messages are persisted in `customer_messages`; a customer's account can only read its linked customer conversation. Workers cannot access the staff inbox. This feature stores message text in the configured application database; it does not send messages through Supabase or an external messaging provider.

## Repair QR tracking and completion reports

Every repair receives a unique, randomly generated tracking token. Administrators can open **Repairs → Customer repair tracking QR** to view or download its QR. Scanning the code opens `/track/<token>` without requiring a customer sign-in. The public page exposes only the ticket number, device name/model, customer-visible progress messages, due date, the worker's completion report, and repair photos. It never returns customer contact details, device serial numbers, or internal work notes. Treat the QR/link like a customer handout: anyone who has it can view that limited tracking information. The public QR page requires the frontend to be reachable from the scanner; a `localhost` QR only works on the same device, so use a deployed URL or open the frontend through a LAN-reachable address for phone testing.

When a worker marks a repair complete, they must enter diagnosis, parts used (including an explicit “No parts used” when applicable), and test results. Before/after image uploads are optional and stored in the private `repair-images` bucket. The customer portal and QR tracker show the report; authenticated admin/worker views can open the private photo files using short-lived links. Migration `0014_repair_tracking_and_reports` adds the repair fields, assigns a unique token to each existing repair without deleting records, and adds PostgreSQL row policies for token-scoped public tracking.

Take a provider-managed database backup or snapshot before each migration. Keep scheduled backups and point-in-time recovery enabled where available, restrict backup access, and periodically restore a copy into a separate non-production database to confirm the backup works. Never test migrations against the only copy of business data.

## Supabase Storage

Storage calls run through the backend. Keep `SUPABASE_SECRET_KEY` (or the legacy backend-only `SUPABASE_SERVICE_ROLE_KEY`) out of Vite variables, source files, and browser bundles. Set `SUPABASE_URL` and the secret in the backend environment. The setup command `python -m app.setup_storage` creates or configures the application's buckets as private, enforces upload size/MIME limits, and stops if a bucket is public. Downloads use short-lived signed URLs. Production Render configuration requires storage credentials; leave `REQUIRE_SUPABASE_STORAGE=false` only when a deployment intentionally does not provide storage.

## Deployment configuration

### Backend on Render

The repository includes `render.yaml` and `backend/Dockerfile`. Create a Render web service from the repository and configure these service environment variables in Render's secret/config panel:

- `APP_ENV=production`
- `LOCAL_DEV_AUTH=false`
- `DATABASE_URL` (managed PostgreSQL)
- `JWT_SECRET` (unique random value of at least 32 characters; Render generates one from the blueprint)
- `JWT_ALGORITHM=HS256`
- `ACCESS_TOKEN_MINUTES=30`
- `CORS_ORIGINS` (comma-separated exact HTTPS frontend origins)
- `SUPABASE_URL`
- `SUPABASE_SECRET_KEY`
- `REQUIRE_SUPABASE_STORAGE=true`

Render builds from `backend/Dockerfile`, applies `alembic upgrade head`, starts Uvicorn on the assigned port, and checks `/health`. Render must be able to reach the PostgreSQL host. Do not add a public wildcard CORS origin.

### Frontend on Vercel

Import the repository into Vercel with the project root as the root directory. Build command: `npm run build`; output directory: `dist`. Add `VITE_API_URL` with the deployed API's `/api/v1` base URL, for example `https://your-api.example.com/api/v1`. Add the exact deployed Vercel origin to backend `CORS_ORIGINS`. `vercel.json` serves SPA routes through `index.html`.

Vite variables are public build-time values. Only `VITE_API_URL` belongs there; never place database, JWT signing, or Supabase secret keys in frontend variables. After updating the frontend URL or CORS list, rebuild/redeploy the corresponding host service.

## Demo data

The dashboard contains illustrative sample financial amounts, charts, revenue mix, and exports when no persisted ledger response is loaded. These are labeled as sample/illustrative. They are not business records. The sample display does not write to or replace database records.

## Verification

Run the requested checks from the project root:

```powershell
npm.cmd run typecheck
npm.cmd test
npm.cmd run build
```

Run backend tests from `backend/`:

```powershell
python -c "import run_dev, pytest; raise SystemExit(pytest.main(['-q']))"
```

The deployment will not be live until you configure the database, frontend/backend host settings, exact CORS origin, and Supabase secrets in your hosting accounts. No credentials are needed in chat.
