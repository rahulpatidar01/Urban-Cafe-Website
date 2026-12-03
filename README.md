# ☕ Urban Café – QR Ordering & Restaurant Management System

Full-stack upgrade of the Urban Café website: **QR table ordering → live kitchen → automatic combined bill → Razorpay / cash → receipt**.

* **Frontend** – HTML5, CSS3, vanilla JS (customer site, admin dashboard, kitchen display) → Netlify
* **Backend** – Python, Flask, Flask-SocketIO, MySQL (`mysql-connector-python`) → any Python host (Render, Railway, VPS …)
* **Integrations** – Razorpay (REST + signature/webhook verification), Cloudinary (image upload), `qrcode` (table QR PNGs)

## 1. What is in the box

| Area | Highlights |
|---|---|
| Customer (mobile-first) | Landing page (original sections kept), live menu from DB, search, category filter, variants, special instructions, cart, order tracking with item-wise status, notification centre (stored in DB + live + browser notifications), digital invoice, online/cash payment |
| QR tables | One unguessable token per table (`/menu.html?table=TOKEN`), backend verifies the token, creates/joins the table session, many customers + many orders per session, no accounts |
| Auto billing | All items SERVED → configurable grace period (default 120 s) → any new order **resets** it → one combined bill → session locked → pay → session closed |
| Payments | Razorpay order created on server, checkout signature verified on server, webhook verified + idempotent, duplicate/failed/amount-mismatch handled, only one successful payment per bill (DB constraint). Cash stays **pending until counter staff confirms** |
| Offers | Admin-configured % or fixed discount, min bill, max cap, validity, coupon, online-only. Computed on the server and frozen on the bill |
| Admin | Dashboard, products (+variants, image upload, out-of-stock), categories, tables & QR (download/print), orders, offers, payments & bills, reports (+CSV), settings, staff logins, audit log, contact messages |
| Kitchen | Separate login & display, tickets update in real time, per-item NEW → ACCEPTED → PREPARING → READY → SERVED |
| Roles | `admin` (everything) · `kitchen` (orders/items only) · `counter` (orders view, tables, payments, **cash confirmation**) |

### Extra feature: add-on orders after items were served
* Items served and the customer orders more **during the grace period** → countdown resets and the new order joins the **same** bill.
* Bill already generated but **unpaid** and the customer wants more → staff clicks **Reopen for more orders** (Tables page). The session unlocks, and when everything is served again the **same bill is regenerated** (revision +1, audited, never a second bill).

## 2. Folder structure
```
Urban-Cafe/
├─ frontend/   index.html menu.html cart.html order-tracking.html bill.html payment.html
│              admin/*.html  kitchen/kitchen.html  css/  js/  assets/
├─ backend/    app.py config.py extensions.py manage.py requirements.txt Procfile
│              routes/ services/ sockets/ middleware/ utils/ models/ controllers/
├─ database/   schema.sql sample_data.sql backup.sh migrations/
├─ tests/      test_auth.py test_products.py test_orders.py test_billing.py test_payments.py
├─ .env.example  .gitignore  netlify.toml  README.md
```

## 3. Local development
Requirements: Python 3.10+, MySQL 8 (SQLite works only for quick local trials).

```bash
cd backend
python -m venv venv && source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp ../.env.example .env                              # then edit the values
```
Minimum `.env` for local work:
```
SECRET_KEY=<python -c "import secrets;print(secrets.token_urlsafe(48))">
DATABASE_URL=mysql://root:YOURPASS@127.0.0.1:3306/urban_cafe
FRONTEND_URL=http://localhost:5000
CORS_ORIGINS=http://localhost:5000
SERVE_FRONTEND=true
```

### Database
```bash
mysql -u root -p -e "CREATE DATABASE urban_cafe CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
mysql -u root -p urban_cafe < ../database/schema.sql        # or: python manage.py init-db
python manage.py seed                                        # sample menu, 10% online offer, tables 01-05 (optional)
python manage.py create-admin                                # prompts for email + password (min 10 chars) – nothing is hard-coded
python manage.py create-staff kitchen                        # kitchen login
python manage.py create-staff counter                        # cashier login
python app.py                                                # http://localhost:5000
```
Open `http://localhost:5000` (site), `/admin/login.html` (admin / staff), `/kitchen/kitchen.html` (kitchen).

### QR codes
Admin → **Tables & QR** → add tables → **QR** → Download / Print (or **Print all QR**). The QR encodes `FRONTEND_URL/menu.html?table=<secure token>`. “Regenerate” issues a new token and invalidates the printed one. **Set `FRONTEND_URL` to your real public site before printing QR codes.** To test from a phone on your Wi-Fi, use your PC's LAN address (e.g. `http://192.168.1.5:5000`) in `FRONTEND_URL` and `CORS_ORIGINS`.

## 4. Razorpay setup
1. Razorpay Dashboard → **Test mode** → Settings → API Keys → put `RAZORPAY_KEY_ID` / `RAZORPAY_KEY_SECRET` in `backend/.env` (the secret never reaches the browser).
2. Settings → **Webhooks** → add `https://YOUR-BACKEND/api/payments/webhook`, events `payment.captured`, `payment.failed`, `payment.authorized`, `order.paid`; set a secret and copy it to `RAZORPAY_WEBHOOK_SECRET`.
3. Test with Razorpay's test UPI/cards. Switch to live keys only after the checklist in §8.

Flow: *create (server computes amount & discount) → checkout → server verifies HMAC signature → webhook confirms (idempotent) → bill PAID → session CLOSED*. A late second capture of an already-paid bill is recorded as **“refund required”** and raises an admin alert.

### Demo payment mode (no Razorpay account needed)
For a college demo, set `DEMO_PAYMENTS=true` in `backend/.env` and restart. "Pay online" then opens a clearly labelled **demo checkout** with *Simulate success / Simulate failure* buttons. Everything after that is the real flow (discount, bill PAID, receipt, notifications, session closed, reports). Off by default; **never enable in production**.

## 5. Cloudinary
Set `CLOUDINARY_CLOUD_NAME / API_KEY / API_SECRET`. Product & category images uploaded in the admin go to Cloudinary. Without them, images are stored in `backend/uploads` (fine locally, **lost on most cloud hosts**).

## 6. Deployment
**Database** – any hosted MySQL 8 (Aiven, Railway, DigitalOcean, AWS RDS …). Import `database/schema.sql`. Use `DATABASE_URL=mysql://user:pass@host:3306/urban_cafe?ssl=true` if TLS is required.

**Backend (Render / Railway / VPS)**
```
Build:  pip install -r backend/requirements.txt
Start:  cd backend && gunicorn -k gthread -w 1 --threads 100 -b 0.0.0.0:$PORT app:app
```
Run **one worker** (Socket.IO rooms and the rate limiter are per-process; use a Redis message queue + Flask-Limiter if you scale out). Set every variable from `.env.example`, with `SERVE_FRONTEND=false` and `FRONTEND_URL` / `CORS_ORIGINS` = your Netlify URL. Run `python manage.py create-admin` once in the host's shell. HTTPS comes from the host (required by Razorpay and browser notifications).
The bill-generation scheduler is a background thread inside the web process – the service must stay awake (avoid free tiers that sleep, otherwise bills won't auto-generate on time).

**Frontend (Netlify)** – connect the repo (`netlify.toml` publishes `frontend/`) or drag-and-drop the `frontend` folder. Edit **`frontend/js/config.js`**:
```js
window.UC_CONFIG = { API_BASE: "https://your-backend.example.com", SOCKET_URL: "https://your-backend.example.com" };
```
No frontend change or redeploy is needed when you add products – the menu is loaded from the database.

**Backups** – `database/backup.sh` (mysqldump, 14-day retention) via cron, plus your provider's automated snapshots.

## 7. Tests
```bash
cd tests && python -m unittest discover -p "test_*.py"
```
52 automated tests (they run on SQLite through the same SQL layer) cover: roles/auth, menu CRUD & live reflection, QR/session isolation, multi-order sessions, item-level status flow, notifications, the grace-period countdown + reset, combined bill, locked sessions, no duplicate bills, reopen-and-regenerate, discount maths & limits, cash pending/confirm, Razorpay signature, webhook signature, idempotency, failed/duplicate/mismatched payments and reports.

## 8. Go-live checklist (needs your real accounts/devices)
- [ ] MySQL: import schema, create admin/staff, run a few orders (automated tests used SQLite)
- [ ] Razorpay **test mode** payment from a phone; webhook delivered and visible in `payment_events`
- [ ] Cloudinary image upload from Admin → Products
- [ ] Generate QR for every table; scan with an Android phone and an iPhone
- [ ] Order from two phones on the same table; both see the same session & combined bill
- [ ] Check layouts on phone / tablet / laptop; kitchen display on the kitchen tablet
- [ ] Browser notification permission prompt (needs HTTPS)
- [ ] Confirm tax % / GSTIN / discount-before-or-after-tax with your accountant (Settings page)
- [ ] Only then switch to Razorpay **live** keys

## 9. Security notes
PBKDF2-SHA256 password hashing · signed expiring bearer tokens (no cookies → no CSRF surface) · role checks on every admin route · CORS limited to `CORS_ORIGINS` · parameterised SQL · all user text HTML-escaped when rendered · per-IP rate limits on login, join, order, payment, contact · 192-bit QR tokens · customer session tokens stored hashed (SHA-256) · server-side price/discount/total calculation · Razorpay checkout & webhook HMAC verification, idempotent events · DB constraints: one open session per table, one bill per session, one successful payment per bill · audit log of admin actions · secrets only via environment.

## 10. Known limits
* Browser notifications work while the site is open (tab may be in background). True Web-Push to a closed browser and SMS/WhatsApp need an external provider: set `SMS_WEBHOOK_URL` to your provider relay; deliveries are logged in `notification_deliveries`.
* Gallery/review sections on the landing page are static content (not DB-driven).
* Default discount rule is “on bill total incl. tax” (as in the brief's example); switch in Settings if your tax rules differ.
