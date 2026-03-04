# Procore Export to Excel (Budget + Direct Costs)

Exports data from Procore for all Active projects into an Excel workbook:
- Projects
- Budget (detail or summary rows from the first Budget View)
- Direct Costs (headers)
- Direct Cost Line Items (detail)

## What this repo includes
- `procore_export.py` Export script (creates `procore_export.xlsx`)
- `procore_oauth_bootstrap.py` One-time browser login to create/refresh `procore_tokens.json`
- `run_export_auto.bat` Runs export, and if auth fails, reauthorizes then retries. Also creates an archived copy.
- `.gitignore` Prevents committing secrets and output files
- `procore_env.bat.template` Template for local environment variables (DO NOT commit your real one)

## Prerequisites
- Windows
- Python 3.x installed
- Packages:
  - `pip install requests pandas openpyxl`

## Setup (local)
1) Copy `procore_env.bat.template` to `procore_env.bat`
2) Edit `procore_env.bat` and set:
   - `PROCORE_COMPANY_ID`
   - `PROCORE_CLIENT_ID`
   - `PROCORE_CLIENT_SECRET`

> Keep `procore_env.bat` private. It contains your client secret.

3) Run OAuth bootstrap once (creates `procore_tokens.json`):
- Double click `run_export_auto.bat` (it will reauth automatically if needed)
  - OR run `python procore_oauth_bootstrap.py` from Command Prompt

## Running
- Double click `run_export_auto.bat`

Outputs:
- Latest: `procore_export.xlsx`
- Archive copies: `archive\procore_export_YYYYMMDD_HHMMSS.xlsx`

## When to reauthorize
You only need a full browser reauth if:
- Export fails with token/auth errors (401, invalid_client, invalid_grant), or
- You reset your Procore OAuth client secret, or
- `procore_tokens.json` is missing/corrupted

`run_export_auto.bat` handles this automatically by running the bootstrap and retrying.

## Security / What NOT to commit
This repo intentionally ignores:
- `procore_env.bat`
- `procore_tokens.json`
- `procore_export.xlsx`
- `archive/`

Do not paste tokens or secrets into code before publishing.

## Notes
- Budget data depends on Procore Budget Views. This export uses the first view returned by the API.
- Direct cost detail comes from direct cost line items. Availability depends on Procore permissions and tool access.

## Troubleshooting

### Export fails and immediately closes
- Run from Command Prompt so you can see the output:
  - `cd path\to\repo`
  - `run_export_auto.bat`
- The BAT file should pause at the end and show errors.

### `401 Unauthorized` from `https://login.procore.com/oauth/token`
Causes:
- Wrong `PROCORE_CLIENT_ID` or `PROCORE_CLIENT_SECRET`
- Tokens out of sync with the current client secret
Fix:
- Reauthorize (bootstrap) to regenerate `procore_tokens.json`
  - `python procore_oauth_bootstrap.py`
  - or just run `run_export_auto.bat` which will do it automatically

### `{"error":"invalid_client"}`
Cause:
- Client ID/Secret are wrong, swapped, or not set in `procore_env.bat`
Fix:
- Recheck `procore_env.bat` values and rerun

### `403 ... {"errors":["App is not connected to this company."]}`
Cause:
- The app version is not installed to your Procore company.
Fix:
- In Procore: Company Tools -> Admin -> App Management -> Install App (Custom App)
- Install the correct Production App Version Key for your environment

### `403 Forbidden` or missing projects/data
Causes:
- Your user/app does not have permissions to all projects or financial tools
Fix:
- Ensure the app is installed to the needed projects
- Confirm your user has access to the Project Directory and relevant financial tools (Budget, Direct Costs)
- If you only see a subset of Active projects, permissions are the likely reason

### Budget sheet looks wrong or empty
Causes:
- No budget views available on some projects
- API returns view metadata but not rows
Fix:
- Verify projects have a Budget View and you have access
- Consider switching the export to use `summary_rows` instead of `detail_rows` if needed

### Where are secrets stored?
- `procore_env.bat` contains Client ID/Secret (local only, ignored by git)
- `procore_tokens.json` contains refresh token (local only, ignored by git)

### Verify the export (quick checklist)
After a run, open `procore_export.xlsx` and check:

1) **Projects**
- Does the row count match the Active projects you expect?
- Spot check 1 or 2 project names and IDs.

2) **Budget**
- Pick a known project and filter `project_id` to that value.
- Confirm you see expected WBS / cost code fields and budget dollars.
- If Budget rows are missing for some projects, those projects may not have budgets enabled or you may lack permissions.

3) **DirectCosts**
- Filter to a known project and confirm you see direct cost records.
- If empty for a project, confirm the project uses Direct Costs in Procore and your user has access.

4) **DirectCostLineItems**
- Filter to a known direct cost ID and confirm you see line items.
- Confirm there are fields that identify coding (cost code, cost type, WBS segments). If not present, your account may restrict that endpoint or the tool configuration differs.

5) **Numbers are numeric**
- In Excel, click a few amount cells and confirm they are numbers (not left-aligned text).
- If you see text numbers, re-run after confirming the script’s numeric coercion is enabled.

6) **Reconcile one project**
- For one project, reconcile a small slice:
  - Budget total (for a cost code)
  - vs Direct cost line items total for that same code
- If they do not tie, check whether the Budget View is the correct one (this export uses the first Budget View returned by the API).
