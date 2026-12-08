"""Second data source: the live LeadFlow API (Project 2). Optional."""
import httpx

from insightflow.config import settings


def lead_summary(days: int = 7, client: httpx.Client | None = None) -> dict:
    own = client is None
    client = client or httpx.Client(timeout=10)
    try:
        r = client.get(f"{settings.leadflow_url}/reports/summary", params={"days": days})
        r.raise_for_status()
        return {"available": True, **r.json()}
    except Exception as e:
        return {"available": False, "error": f"{type(e).__name__}: {e}"}
    finally:
        if own:
            client.close()
