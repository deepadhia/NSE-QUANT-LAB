"""Bounded read-only audit probe of Market Lab NSE endpoints across 8 representative stocks + Nifty 500 CSV."""
import csv
import io
import json
import sys
import time
import urllib.parse
from pathlib import Path

EXT_ML = Path(__file__).resolve().parents[2] / "external" / "market-lab"
sys.path.insert(0, str(EXT_ML))

from sm import market as M  # noqa: E402
from sx import universe as U  # noqa: E402

NSE = "https://www.nseindia.com/api"
SAMPLES = ["RELIANCE", "TCS", "HDFCBANK", "BAJFINANCE", "MARUTI", "SUNPHARMA", "HAL", "TRENT"]
OUT = Path(__file__).resolve().parent / "nse_sample_probe.json"


def probe():
    results = {"probed_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "nifty500": {}, "samples": {}}
    # 1. Nifty 500 CSV check
    try:
        raw_csv = M.get("https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv", 20).decode()
        rows = list(csv.DictReader(io.StringIO(raw_csv)))
        inds = sorted({r.get("Industry", "") for r in rows})
        results["nifty500"] = {"ok": True, "count": len(rows), "unique_industries": len(inds), "sample_keys": list(rows[0].keys()) if rows else []}
    except Exception as e:
        results["nifty500"] = {"ok": False, "error": str(e)}

    # 2. Sample 8 companies on the exact endpoints used by lab/research.py and sx/universe.py
    for sym in SAMPLES:
        rec = {}
        try:
            integ = M.get_json(f"{NSE}/NextApi/apiClient/GetQuoteApi?functionName=getIntegratedFilingData&symbol={urllib.parse.quote(sym)}", 20) or []
            rec["integrated_count"] = len(integ)
            rec["integrated_keys"] = sorted({k for r in integ for k in r.keys()}) if integ else []
            rec["integrated_quarters_all"] = sorted({r.get("gfrQuaterEnded") for r in integ if r.get("gfrQuaterEnded")})
            rec["integrated_kinds"] = sorted({r.get("gfrConsolidated") for r in integ if r.get("gfrConsolidated") is not None})
            rec["integrated_first3"] = integ[:3]
            rec["integrated_last2"] = integ[-2:] if len(integ) >= 2 else integ
        except Exception as e:
            rec["integrated_error"] = str(e)
        time.sleep(0.5)

        try:
            rcmp = M.get_json(f"{NSE}/results-comparision?symbol={urllib.parse.quote(sym)}", 20) or {}
            rdata = rcmp.get("resCmpData") or []
            rec["results_cmp_count"] = len(rdata)
            rec["results_cmp_keys"] = sorted(rdata[0].keys()) if rdata else []
            rec["results_cmp_first"] = rdata[0] if rdata else None
        except Exception as e:
            rec["results_cmp_error"] = str(e)
        time.sleep(0.5)

        try:
            q = U.quote(sym)
            rec["quote_fields"] = q
        except Exception as e:
            rec["quote_error"] = str(e)
        time.sleep(0.5)

        results["samples"][sym] = rec

    OUT.write_text(json.dumps(results, indent=2, default=str))
    print(f"Wrote {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    probe()
