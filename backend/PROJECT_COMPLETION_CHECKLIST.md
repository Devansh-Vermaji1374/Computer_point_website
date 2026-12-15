# Computer Point Intelligence completion checklist

Updated: 2026-12-10
Scope: existing repository; active local SQLite only; no deployment.

## Verified baseline
- [x] Existing React/Vite frontend and FastAPI backend inspected.
- [x] Four role workspaces and backend access checks were exercised against the local API in the previous phase.
- [x] Repair assignment, worker updates, customer timeline privacy, payment, inventory consumption, and restart persistence were exercised against local SQLite in the previous phase.
- [x] The configured database is local SQLite (`backend/computer_point.db`); hosted target was not touched.
- [x] A pre-0010 local backup exists at `backend/.local-backups/computer_point_pre_0010_supplier_purchasing_20261210_015253.sqlite`.

## Phase 4 work completed
- [x] CRM-backed searchable customer selection on Orders, Printing and Form Filling; UI regression test covers association.
- [x] Ledger text search, date range and type filters; budget date/name filters, category validation, and duplicate period guard.
- [x] Supplier search/create/edit/deactivate API. Deactivation is soft and preserves history.
- [x] Purchase order schema and API: multiple product lines, quantities, unit costs, tax rate/amount, total, expected date, notes, status, idempotent creation, search and filtering.
- [x] Partial/full receipt records with unique references, quantity bounds, product locking, inventory movements, and retry protection.
- [x] Supplier invoices with duplicate invoice protection, purchase-order total cap, due date, partial payment, paid/outstanding balance.
- [x] Supplier payments create one linked, idempotent expense transaction per payment; invoice total is not booked a second time when paid. This is cash-expense recognition; payable balance lives on the supplier invoice.
- [x] Dedicated dark-theme Suppliers screen supports supplier CRUD, product-based purchase orders, receipts, invoices and partial payments.
- [x] API tested against original local database using clearly labelled `[PHASE4 TEST]` supplier/product and retained PO, receipt, invoice, payment records. Receipt and payment retries returned existing records; received quantity and partial balance matched expectations.
- [x] API restarted; supplier invoice, purchase order and product records remained persisted.
- [x] Additive migrations `0010_supplier_purchasing` and `0011_order_items_inventory_fulfillment` applied to SQLite after backups and candidate validation. Existing business row counts remained unchanged at migration time; SQLite integrity checks passed.
- [x] Inventory-linked order lines, computed totals, order item search/read serialization, fulfillment stock decrement, and manager-authorized partial stock returns with reference idempotency.
- [x] Actual local API verification: delivered a two-unit product line and saw stock decrement from 5 to 3; returned one unit and saw stock become 4; retrying the same return returned the existing record and stock stayed at 4.
- [x] API restarted after the schema response fix; order items serialized from persisted records.
- [x] Backend tests: 29 passed. Frontend tests: 11 passed. TypeScript check passed. Production build passed.
- [x] Architecture and workflow diagrams maintained in `SYSTEM_ARCHITECTURE.md`.

## Phase 5 work completed
- [x] Additive migration `0012_service_workflows` creates persisted `service_pricing_rules` and `service_order_details` and adds supplier PO approval actor/time. SQLite uses Alembic batch-copy for the approval foreign key.
- [x] Migration was run first on a database copy, then on the active local database. Candidate and active `PRAGMA integrity_check` returned `ok`; revision is `0012_service_workflows`; users 6, customers 3, orders 5, transactions 9, products 4, supplier POs 1 remained unchanged at migration.
- [x] Printing jobs persist page count, copies, color mode, paper size, binding, instructions, selected customer, assigned employee, and a price-rule calculation (`page_count × copies × configured rate`). Pricing rules are manager-configurable and recorded in audit logs.
- [x] Form-filling jobs persist application type/details and a required-document checklist. Workers can update checklist completion and an internal completion note. Documents can be uploaded to private customer storage, listed for the linked order, and attached to a matching checklist entry; cross-customer/order document references are rejected.
- [x] Existing worker queue now includes assigned printing and form-filling orders. Their status path supports acceptance, processing, review/quality check, completion, ready for delivery, and delivery. Service-specific backend transitions now match the worker UI through delivery. Internal notes are excluded from customer timelines; public messages and status timestamps remain visible.
- [x] Customer portal timelines include the customer's own printing and form-filling jobs as well as repairs. Customers can upload documents only to their own orders; workers can list/open/upload only on assigned orders; file access returns 404 for other customers' documents.
- [x] Printing/form-filling payments use the existing order payment and financial ledger path with idempotency. Dashboard analytics expose unpaid supplier payables separately from outstanding customer collections; supplier payments continue creating idempotent expense entries.
- [x] Supplier POs now begin `pending_approval`, record approver and timestamp, and cannot receive stock until approved. Partial and complete receipts remain reference-idempotent, including retry of the final receipt after the PO is marked received.
- [x] Dedicated responsive dark-theme Printing and Form Filling workspaces support CRM selection or permitted customer creation, pricing rules, employee assignment, service details, checklist/document attachment, status history, payments, search, loading and error states.
- [x] Phase 5 baseline backend tests: 32 passed; after the service completion transition regression tests, backend suite: 34 passed. Frontend tests: 14 passed. TypeScript check passed. Production build passed.
- [x] No existing business records were changed by the migration; no test data was deleted. Prior phase test rows remain.

### Phase 5 migration backups
- Pre-migration backup: `backend/.local-backups/computer_point_pre_0012_service_workflows_20261210_025358.sqlite`.
- Successful candidate copy: `backend/.local-backups/computer_point_candidate_0012_service_workflows_retry2.sqlite`.
- The first candidate attempt exposed SQLite's unsupported direct FK ALTER; it was discarded as a test copy and the corrected batch migration passed on the second candidate. The active database was only migrated after that successful copy test.

## Remaining audited work
- [ ] Actual private Supabase Storage upload/download, hosted PostgreSQL migration/RLS, and hosted connectivity remain unverified. Local access permissions were tested without sending files to an external service.
- [ ] CSV transaction export exists; supplier, inventory valuation, worker and service-specific exports plus PDF are incomplete.
- [ ] Forecasting remains straight-line period extrapolation; historical trend modeling is incomplete.
- [ ] Customer CRM editing/deactivation and richer customer history need completion.
- [ ] Account activation/deactivation and password reset/change flows need review.
- [ ] Full browser-based Playwright E2E, security/rate-limit and PostgreSQL compatibility suites need execution.
- [ ] Alembic schema comparison on SQLite still reports one pre-existing `orders.assigned_to_id` foreign key drift; new purchasing tables had no remaining schema drift after alignment. Do not auto-rewrite the existing orders table without a separate backup/candidate migration review.

## Next work order
1. Verify private storage against a configured local/test Supabase project and run migration 0012 against a PostgreSQL candidate with a backup; hosted services were not contacted.
2. Add supplier payable and inventory valuation exports plus service-specific CSV/PDF reporting.
3. Improve historical forecasting and customer history.
4. Run browser-based E2E and role-boundary tests against a local server.

## Safety record
- Existing SQLite business rows were not deleted or overwritten.
- Fresh backup and migration candidate copies are retained under `backend/.local-backups/`.
- Pre-0011 backup: `backend/.local-backups/computer_point_pre_0011_order_items_20261210_021448.sqlite`.
- Active local database is migrated through `0012_service_workflows`; no deployment was performed.
- Clearly labelled live test rows are retained; no test cleanup was performed.
- No hosted database, storage bucket, or deployment was changed.

## Phase 5 verification record
- Latest backend run: `32 passed` (`python -m pytest -q` from `backend/`).
- Latest frontend run: `14 passed` (`npm.cmd test -- --run`); `npm.cmd run typecheck` passed; `npm.cmd run build` passed.
- Active local database rechecked after migration: revision `0012_service_workflows`, integrity `ok`; counts users 6, customers 3, orders 5, transactions 9, products 4, supplier POs 1; both Phase 5 tables exist.
- The local HTTP API could not be restarted in the managed environment because loopback socket access is restricted. The Phase 5 API logic is covered through backend tests; a browser-based endpoint-to-UI E2E pass remains outstanding.
- No Phase 5 sample/test records were added to the database during final verification; the migration preserved the existing counts above.
- Follow-up fix: service jobs previously offered `repair_completed` after quality check in the worker UI while the API rejected that transition. Added service-specific worker transitions and regression coverage for printing/form-filling through delivery; backend suite now passes 34 tests.

## Customer communication workflow
- [x] Added additive migration `0013_customer_messages` for persisted, timestamped, read-tracked customer messages. The PostgreSQL migration defines row-level policies for staff access and customer self-access; hosted PostgreSQL was not modified or verified.
- [x] Customers can send/read messages only for their linked CRM profile from **Repair timeline**. Admins/managers can view conversations and reply in **Customer insights**; workers are denied the staff inbox.
- [x] Customer messages create in-app notifications for active admins/managers. Staff inbox opening marks incoming customer messages read; customer portal opening marks staff replies read. Replies are persisted in the same private thread.
- [x] The conversation uses the configured application database and does not depend on Supabase or an external messaging provider.
- [x] Backend suite: 37 passed. Frontend suite: 15 passed. TypeScript check and production build passed.
- [x] Backed up the local SQLite database before migration and tested the migration on a copy. Backup: `backend/.local-backups/computer_point_pre_0013_customer_messages_20261210_150249.sqlite`; migrated candidate: `backend/.local-backups/computer_point_candidate_0013_customer_messages_20261210_150249.sqlite`.
- [x] Active local DB is at `0013_customer_messages`, integrity check `ok`; counts after migration: users 7, customers 6, orders 7, transactions 13, products 4, supplier POs 1, customer messages 0. Existing records remained intact.
- [ ] Live browser-to-API message flow and hosted PostgreSQL RLS still need verification in an environment where local API sockets or a PostgreSQL candidate are available.
