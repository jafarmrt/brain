# Working on this repo

Brain: sales analytics and decision support for a company whose ERP is Rahkaran. Django 5.2 LTS + DRF + PostgreSQL; Persian first (RTL, Jalali calendar). Plan and decisions: `docs/`.

## Confidentiality (most important)

- Real sales data, Excel exports, report screenshots and company-specific names (customers, sales agents, brands, the company name) never go into this repository, its issues or PRs, or any external service. Use the synthetic generator (`backend/ingest/synthetic.py`) for development, tests, fixtures and docs.
- The pre-commit guard (`git config core.hooksPath .githooks`) blocks data files and images; do not bypass it.
- Real configuration (target units, product groups, targets, aliases) is entered in the admin panel on the company server, not in code or migrations. `seed_demo` is for synthetic demos only.

## Architecture rules

- **One source contract.** Every source (Excel, the Rahkaran SQL view) returns the columns in `ingest/contract.py`; nothing downstream knows the source. A new column needs a line in the contract and in `docs/data-contract.md`.
- **Rahkaran is read-only and its schema is unknown here.** `ingest/rahkaran.py` only sends SELECT to one configured view; never write Rahkaran table names, the server or a login into the repo. Driver errors go through `_explained`, because their text can name the server and user. All reads run in `run_scheduler` (`ingest/sync.py`), never in a web request.
- **One definition per KPI.** Metrics live only in `metrics/definitions.py` (label, description shown to users, formula). Views and the front end never compute a KPI themselves. Analyses that are not one number (causes of a change, customer status, RFM, receivables, stock) are calculated in `metrics/drivers.py`, `customers.py`, `rfm.py`, `receivables.py` and `stock.py`, with their labels and explanations also in `definitions.py`.
- **Balances and stock are one day's state**, not documents: a file replaces the same day's rows (`ingest/snapshots.py`). They have no branch, so limited people see only what is wholly theirs (receivables) or nothing (stock).
- **Normalise at the door.** All text goes through `core.normalize` (Arabic ي/ك, digits, spacing) and the admin `ValueAlias` table during import.
- **Only three sales-structure columns are stored**: organisation (branch) → channel → section. «گروه فروش», «حوزه فروش» and «حوزه فروش اصلی» are derived; see `docs/data-contract.md`.
- **Quantities are added up only within one unit family** (`core.UnitOfMeasure.family`); `qty_base` is in the family's base unit.
- **Services are separate from goods** (`Product.kind`, from `SiteSettings.service_level0_values`); metrics default to `kind=product`.
- **Everything the business may change is a setting** (`core.SiteSettings`, admin tables), never a constant.
- **What a person may see** is set per person in the admin panel (`core.UserAccess`, `core.AccessScope`) and decided in `core/access.py`: the data (everything, or branches and target units), the company target, and the pages. Every sales query starts from `metrics.query.scoped_lines`; targets go through `targets.attainment.visible_scopes`; free-text samples and messages are only for `sees_everything(user)`. A new page is a line in `access.PAGES` (`default=False` if it is sensitive), every API view gets `@needs_page`, and the front end hides links and summaries with `can(page)` / `PageLink`.
- **A setting that changes stored values** (services, unit factors, aliases) must also be applied to existing rows in `warehouse/recompute.py`; uploaded files are not kept.
- Admin labels, verbose names and help texts are Persian.

## Front end (`frontend/`)

- React + TypeScript + ECharts, built by Vite into `backend/web/static/web/` (not committed) and served by Django at `/` behind login.
- Persian first: `dir="rtl"`, Persian digits via `format.ts` (`faNumber`, `faDigits`), Jalali month names. One money unit per view (`pickMoneyScale`); never mix تریلیون/میلیارد on a page.
- Global filters live in the URL (`hooks.ts` → `useFilters`); every view must be bookmarkable.
- Never compute a KPI in the front end; ask the API (`metrics/definitions.py`).
- Charts: colour tokens in `styles.css` (validated palette, light and dark); categorical colours follow the entity in fixed slot order; status colours always with a label; legends are HTML, not ECharts; time runs right to left (`xAxis.inverse`).
- Each page answers its question first: a plain-words verdict from the API status, then what to look at first, then charts and tables.
- Dimensions (labels, drill order, filter names) live only in `dimensions.ts`; dates are written in words with `faDate` / `faRange`; table numbers go through `columnValue` so decimals line up.
- `assets/vazirmatn.woff2` keeps its unhashed name in the build because the Django login page uses it.
- CSS uses logical properties (`margin-inline-start`, `inset-inline-start`) so RTL works.

## Checks before pushing

```bash
cd backend
export BRAIN_DEBUG=1
python manage.py makemigrations --check --dry-run
python manage.py test
```

```bash
cd frontend
npm run typecheck
npm test
npm run build
```

Look at changed pages at desktop and phone width (Playwright is installed in cloud sessions).

Tests run on SQLite by default; set `BRAIN_DB_NAME` (and user/password) to run them on PostgreSQL as well.
