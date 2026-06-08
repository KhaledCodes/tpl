"""Merge all TPL CSVs into a single data.json the dashboard can consume."""
import csv
import json
from collections import defaultdict
from pathlib import Path

DATA = Path(__file__).parent / "data"


def read_csv(name):
    with open(DATA / name, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def to_int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def to_float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


SERVICE_TIER_LABELS = {
    "RR": "Research & Reference",
    "DL": "District",
    "NL": "Neighbourhood",
    "RA": "Research Archive",
    "OT": "Other",
}


def main():
    branch_rows = read_csv("branch_info.csv")
    branches = {}
    for r in branch_rows:
        code = r["BranchCode"]
        branches[code] = {
            "code": code,
            "name": r["BranchName"],
            "address": r["Address"],
            "postal": r["PostalCode"],
            "website": r["Website"],
            "phone": r["Telephone"],
            "sqft": to_int(r["SquareFootage"]),
            "physical": r["PhysicalBranch"] == "1",
            "lat": to_float(r["Lat"]),
            "lng": to_float(r["Long"]),
            "ward": r["WardName"],
            "wardNo": to_int(r["WardNo"]),
            "neighbourhood": r["NBHDName"],
            "tier": r["Service Tier"],
            "tierLabel": SERVICE_TIER_LABELS.get(r["Service Tier"], r["Service Tier"]),
            "siteYear": to_int(r["PresentSiteYear"]),
            "features": {
                "publicParking": r["PublicParking"],
                "kidsStop": r["KidsStop"] == "1",
                "leadingReading": r["LeadingReading"] == "1",
                "clc": r["CLC"] == "1",
                "dih": r["DIH"] == "1",
                "teenCouncil": r["TeenCouncil"] == "1",
                "youthHub": r["YouthHub"] == "1",
                "adultLiteracy": r["AdultLiteracyProgram"] == "1",
                "publicWashroom": r["PublicWashroom"] == "1",
                "tplnia": r["TPLNIA"] == "1",
            },
        }

    # annual series keyed by year -> code -> value
    def series(file_, value_col):
        out = defaultdict(dict)
        for r in read_csv(file_):
            year = to_int(r["Year"])
            code = r["BranchCode"]
            out[year][code] = to_int(r[value_col])
        return out

    visits = series("visits.csv", "Visits")
    circulation = series("circulation.csv", "Circulation")
    registrations = series("card_registrations.csv", "Registrations")

    workstation = defaultdict(dict)
    for fname in ("workstation_2012_2017.csv", "workstation_2018_2023.csv"):
        for r in read_csv(fname):
            workstation[to_int(r["Year"])][r["BranchCode"]] = to_int(r["Sessions"])

    # cardholder type circulation
    cardholder = defaultdict(lambda: defaultdict(dict))
    for r in read_csv("circulation_by_cardholder.csv"):
        year = to_int(r["Year"])
        cardholder[year][r["BranchCode"]][r["CardholderType"]] = to_int(r["Circulation"])

    # space rentals — aggregate per branch
    rentals_by_branch = defaultdict(lambda: {"count": 0, "capacity": 0, "types": defaultdict(int)})
    for r in read_csv("space_rentals.csv"):
        code = r["Branch Code"]
        rentals_by_branch[code]["count"] += 1
        rentals_by_branch[code]["capacity"] += to_int(r["MaxCapacity"])
        rentals_by_branch[code]["types"][r["Type"]] += 1

    years_all = sorted(set(visits) | set(circulation) | set(registrations) | set(workstation))

    # annual totals
    totals = {}
    for y in years_all:
        totals[y] = {
            "visits": sum(visits.get(y, {}).values()),
            "circulation": sum(circulation.get(y, {}).values()),
            "registrations": sum(registrations.get(y, {}).values()),
            "workstation": sum(workstation.get(y, {}).values()),
        }

    # branch-level totals across all years (used for leaderboards/map sizing)
    def sum_across(d):
        out = defaultdict(int)
        for y, by in d.items():
            for code, v in by.items():
                out[code] += v
        return dict(out)

    branch_totals = {
        "visits": sum_across(visits),
        "circulation": sum_across(circulation),
        "registrations": sum_across(registrations),
        "workstation": sum_across(workstation),
    }

    # cardholder totals across all branches per year + grand total
    cardholder_totals = {}
    for y, by_branch in cardholder.items():
        agg = defaultdict(int)
        for code, by_type in by_branch.items():
            for t, v in by_type.items():
                agg[t] += v
        cardholder_totals[y] = dict(agg)

    # restructure cardholder per branch (sum across years 2022-2023)
    cardholder_by_branch = defaultdict(lambda: defaultdict(int))
    for y, by_branch in cardholder.items():
        for code, by_type in by_branch.items():
            for t, v in by_type.items():
                cardholder_by_branch[code][t] += v

    rentals_out = {}
    for code, info in rentals_by_branch.items():
        rentals_out[code] = {
            "count": info["count"],
            "capacity": info["capacity"],
            "types": dict(info["types"]),
        }

    data = {
        "branches": branches,
        "years": years_all,
        "totals": {str(y): v for y, v in totals.items()},
        "byYear": {
            "visits": {str(y): visits.get(y, {}) for y in years_all},
            "circulation": {str(y): circulation.get(y, {}) for y in years_all},
            "registrations": {str(y): registrations.get(y, {}) for y in years_all},
            "workstation": {str(y): workstation.get(y, {}) for y in years_all},
        },
        "branchTotals": branch_totals,
        "cardholderTotals": {str(y): v for y, v in cardholder_totals.items()},
        "cardholderByBranch": {code: dict(types) for code, types in cardholder_by_branch.items()},
        "rentals": rentals_out,
        "meta": {
            "source": "Toronto Open Data — CKAN",
            "datasets": [
                "Library Visits",
                "Library Circulation",
                "Library Workstation Usage",
                "Library Card Registrations",
                "Library Branch General Information",
                "Library Circulation by Cardholder Type",
                "Library Branch Space Rentals",
            ],
            "tierLabels": SERVICE_TIER_LABELS,
        },
    }

    out = Path(__file__).parent / "data.json"
    out.write_text(json.dumps(data, separators=(",", ":")))
    print(f"Wrote {out} ({out.stat().st_size:,} bytes)")
    print(f"Years: {years_all}")
    print(f"Branches: {len(branches)}")


if __name__ == "__main__":
    main()
