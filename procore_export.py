import os
import time
import json
from urllib.parse import urljoin

import requests
import pandas as pd

# -----------------------
# REQUIRED ENV VARS
# -----------------------
COMPANY_ID = os.getenv("PROCORE_COMPANY_ID", "").strip()
CLIENT_ID = os.getenv("PROCORE_CLIENT_ID", "").strip()
CLIENT_SECRET = os.getenv("PROCORE_CLIENT_SECRET", "").strip()

# -----------------------
# CONSTANTS
# -----------------------
API_BASE = "https://api.procore.com"
OAUTH_TOKEN_URL = "https://login.procore.com/oauth/token"

TOKENS_FILE = "procore_tokens.json"   # created by bootstrap
OUTFILE = os.getenv("PROCORE_OUTFILE", "procore_export.xlsx")

PER_PAGE = int(os.getenv("PROCORE_PER_PAGE", "100"))
MAX_PAGES = int(os.getenv("PROCORE_MAX_PAGES", "500"))  # safety

if not all([COMPANY_ID, CLIENT_ID, CLIENT_SECRET]):
    raise SystemExit(
        "Missing env vars. Set: PROCORE_COMPANY_ID, PROCORE_CLIENT_ID, PROCORE_CLIENT_SECRET"
    )


def load_tokens() -> dict:
    if not os.path.exists(TOKENS_FILE):
        raise RuntimeError(
            f"Missing {TOKENS_FILE}. Run procore_oauth_bootstrap.py to create it."
        )
    with open(TOKENS_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_tokens(payload: dict) -> None:
    with open(TOKENS_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)


def refresh_access_token() -> str:
    tokens = load_tokens()
    refresh_token = tokens.get("refresh_token")
    if not refresh_token:
        raise RuntimeError(f"No refresh_token in {TOKENS_FILE}")

    data = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
    }
    r = requests.post(OAUTH_TOKEN_URL, data=data, timeout=60)
    if r.status_code == 401:
        raise RuntimeError(f"401 Unauthorized refreshing token. Response: {r.text}")
    r.raise_for_status()
    payload = r.json()

    # refresh tokens rotate: save the new one for next run
    save_tokens(payload)

    access_token = payload.get("access_token")
    if not access_token:
        raise RuntimeError(f"No access_token in refresh response: {payload}")
    return access_token


def procore_headers(access_token: str) -> dict:
    return {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/json",
        "Procore-Company-Id": str(COMPANY_ID),
    }


def get_json(access_token: str, url_or_path: str, params: dict | None = None):
    if url_or_path.startswith("http"):
        url = url_or_path
    else:
        url = urljoin(API_BASE, url_or_path)

    r = requests.get(url, headers=procore_headers(access_token), params=params or {}, timeout=120)
    if r.status_code in (401, 403):
        raise RuntimeError(f"{r.status_code} calling {url}. Response: {r.text}")
    r.raise_for_status()
    return r.json()


def paged_list(access_token: str, path_or_url: str, params: dict) -> list:
    all_rows = []
    for page in range(1, MAX_PAGES + 1):
        p = dict(params)
        p["page"] = page
        p["per_page"] = PER_PAGE
        rows = get_json(access_token, path_or_url, p)
        if not rows:
            break
        if not isinstance(rows, list):
            raise RuntimeError(f"Expected list from {path_or_url}, got: {type(rows)}")
        all_rows.extend(rows)
    return all_rows


def list_active_projects(access_token: str) -> list[dict]:
    return paged_list(
        access_token,
        "/rest/v1.1/projects",
        {"company_id": COMPANY_ID, "status": "Active"},
    )


def list_direct_costs(access_token: str, project_id: int) -> list[dict]:
    return paged_list(
        access_token,
        f"/rest/v1.0/projects/{project_id}/direct_costs",
        {},
    )


def list_direct_cost_line_items(access_token: str, project_id: int, direct_cost_id: int) -> list[dict]:
    """
    Try the per-direct-cost line item endpoint first.
    If an account uses a different list endpoint, fall back gracefully.
    """
    # Common pattern in Procore: direct_costs/{id}/line_items
    primary = f"/rest/v1.0/projects/{project_id}/direct_costs/{direct_cost_id}/line_items"
    try:
        return paged_list(access_token, primary, {})
    except Exception as e:
        # Fallback: some accounts expose a project-level line items list
        # We pull and then filter to this direct_cost_id.
        fallback = f"/rest/v1.0/projects/{project_id}/direct_costs/line_items"
        try:
            all_items = paged_list(access_token, fallback, {})
            return [x for x in all_items if str(x.get("direct_cost_id")) == str(direct_cost_id)]
        except Exception:
            # Return empty if neither works; keep exporting other data.
            print(f"  Direct cost line items ERROR for DC {direct_cost_id}: {e}")
            return []


def get_budget_from_first_view(access_token: str, project_id: int) -> list[dict]:
    """
    Uses the first budget view and follows links.detail_rows (preferred) or links.summary_rows.
    """
    views = paged_list(access_token, "/rest/v1.0/budget_views", {"project_id": project_id})
    if not views:
        return []

    view = views[0]
    links = view.get("links") or {}

    detail_link = links.get("detail_rows")
    summary_link = links.get("summary_rows")

    if isinstance(detail_link, str) and detail_link:
        return paged_list(access_token, detail_link, {})

    if isinstance(summary_link, str) and summary_link:
        return paged_list(access_token, summary_link, {})

    return [view]


def flatten_records(records: list[dict]) -> pd.DataFrame:
    if not records:
        return pd.DataFrame()
    return pd.json_normalize(records)


def coerce_numeric_columns(df: pd.DataFrame) -> pd.DataFrame:
    """
    Convert common money/qty fields that may arrive as strings into numbers.
    """
    if df.empty:
        return df

    patterns = (
        "amount", "total", "cost", "price", "qty", "quantity",
        "rate", "unit_cost", "hours", "tax", "retainage"
    )

    for col in df.columns:
        c = col.lower()
        if any(p in c for p in patterns):
            # Only attempt conversion if it's object/string-like
            if df[col].dtype == object:
                df[col] = pd.to_numeric(df[col], errors="coerce")

    return df


def stringify_id_columns(df: pd.DataFrame) -> pd.DataFrame:
    """
    Prevent Excel scientific notation for large IDs.
    Converts columns that look like IDs to strings.
    """
    if df.empty:
        return df

    for col in df.columns:
        c = col.lower()
        if c == "id" or c.endswith("_id") or c.endswith(".id"):
            if col in df.columns:
                df[col] = df[col].astype("string")
    return df


def main():
    access_token = refresh_access_token()

    print("Pulling active projects...")
    projects = list_active_projects(access_token)
    print(f"Active projects: {len(projects)}")

    projects_df = flatten_records(projects)
    if not projects_df.empty:
        keep = [c for c in ["id", "name", "status", "project_number", "address", "city", "state", "zip"] if c in projects_df.columns]
        projects_df = projects_df[keep].rename(columns={"id": "project_id"})

    all_direct_costs = []
    all_direct_cost_line_items = []
    all_budget_rows = []

    for i, p in enumerate(projects, start=1):
        project_id = p["id"]
        project_name = p.get("name", "")
        print(f"[{i}/{len(projects)}] Project {project_id} | {project_name}")

        # Direct Costs (headers)
        dcs = []
        try:
            dcs = list_direct_costs(access_token, project_id)
            for row in dcs:
                if isinstance(row, dict):
                    row["project_id"] = project_id
            all_direct_costs.extend([r for r in dcs if isinstance(r, dict)])
            print(f"  Direct costs: {len(dcs)}")
        except Exception as e:
            print(f"  Direct costs ERROR: {e}")

        # Direct Cost Line Items (detail)
        try:
            li_count = 0
            for dc in dcs:
                dc_id = dc.get("id")
                if dc_id is None:
                    continue
                items = list_direct_cost_line_items(access_token, project_id, dc_id)
                for it in items:
                    if isinstance(it, dict):
                        it["project_id"] = project_id
                        it["direct_cost_id"] = dc_id
                all_direct_cost_line_items.extend([r for r in items if isinstance(r, dict)])
                li_count += len(items)
            print(f"  Direct cost line items: {li_count}")
        except Exception as e:
            print(f"  Direct cost line items ERROR: {e}")

        # Budget rows
        try:
            budget = get_budget_from_first_view(access_token, project_id)
            for row in budget:
                if isinstance(row, dict):
                    row["project_id"] = project_id
            all_budget_rows.extend([r for r in budget if isinstance(r, dict)])
            print(f"  Budget rows: {len(budget)}")
        except Exception as e:
            print(f"  Budget ERROR: {e}")

        time.sleep(0.2)

    direct_costs_df = flatten_records(all_direct_costs)
    direct_cost_line_items_df = flatten_records(all_direct_cost_line_items)
    budget_df = flatten_records(all_budget_rows)

    # Coerce numeric columns and stringify IDs for Excel friendliness
    for df in [projects_df, direct_costs_df, direct_cost_line_items_df, budget_df]:
        coerce_numeric_columns(df)
        stringify_id_columns(df)

    print("Writing Excel...")
    with pd.ExcelWriter(OUTFILE, engine="openpyxl") as writer:
        projects_df.to_excel(writer, sheet_name="Projects", index=False)
        direct_costs_df.to_excel(writer, sheet_name="DirectCosts", index=False)
        direct_cost_line_items_df.to_excel(writer, sheet_name="DirectCostLineItems", index=False)
        budget_df.to_excel(writer, sheet_name="Budget", index=False)

    print(f"Done: {OUTFILE}")


if __name__ == "__main__":
    main()