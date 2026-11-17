# Working on this repo

Brain: sales analytics and decision support for a company whose ERP is Rahkaran. Django 5.2 LTS + DRF + PostgreSQL; Persian first (RTL, Jalali calendar). Plan and decisions: `docs/`.

## Confidentiality (most important)

- Real sales data, Excel exports, report screenshots and company-specific names (customers, sales agents, brands, the company name) never go into this repository, its issues or PRs, or any external service. Use the synthetic generator (`backend/ingest/synthetic.py`) for development, tests, fixtures and docs.
- The pre-commit guard (`git config core.hooksPath .githooks`) blocks data files and images; do not bypass it.
- Real configuration (target units, product groups, targets, aliases) is entered in the admin panel on the company server, not in code or migrations. `seed_demo` is for synthetic demos only.

## Architecture rules

- **One source contract.** Every source (Excel now, Rahkaran SQL view later) returns the columns in `ingest/contract.py`; nothing downstream knows the source. A new column needs a line in the contract and in `docs/data-contract.md`.
- **One definition per KPI.** Metrics live only in `metrics/definitions.py` (label, description shown to users, formula). Views and the front end never compute a KPI themselves.
- **Normalise at the door.** All text goes through `core.normalize` (Arabic ي/ك, digits, spacing) and the admin `ValueAlias` table during import.
- **Only three sales-structure columns are stored**: organisation (branch) → channel → section. «گروه فروش», «حوزه فروش» and «حوزه فروش اصلی» are derived; see `docs/data-contract.md`.
- **Quantities are added up only within one unit family** (`core.UnitOfMeasure.family`); `qty_base` is in the family's base unit.
- **Services are separate from goods** (`Product.kind`, from `SiteSettings.service_level0_values`); metrics default to `kind=product`.
- **Everything the business may change is a setting** (`core.SiteSettings`, admin tables), never a constant.
- **Branch access** (`core.AccessScope`) is applied in `metrics.query.scoped_lines`; every new query must start there.
- Admin labels, verbose names and help texts are Persian.

## Checks before pushing

```bash
cd backend
export BRAIN_DEBUG=1
python manage.py makemigrations --check --dry-run
python manage.py test
```

Tests run on SQLite by default; set `BRAIN_DB_NAME` (and user/password) to run them on PostgreSQL as well.
