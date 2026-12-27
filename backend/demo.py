"""Try the calling agent against a running local API."""

import json

import httpx


def simulate(client: httpx.Client) -> None:
    visits = client.get("/visits").raise_for_status().json()
    for visit in visits:
        print(f"{visit['id']:2}  {visit['customer']:8} {visit['appliance']:14} {visit['status']}")
    visit_id = int(input("Visit number: "))
    event = client.post(f"/visits/{visit_id}/calls").raise_for_status().json()
    endpoint = f"/calls/{event['call_id']}/turns"
    print("Use the keypad, then describe the issue, landmark and time.")
    while event["route"] in {"menu", "details"}:
        ctx = event["context"]
        if ctx.get("engine"):
            print(ctx["engine"], json.dumps(ctx["details"], ensure_ascii=False))
        if ctx.get("faq_id"):
            print("FAQ:", ctx["faq_id"])
        print(event["message"])
        body = {"turn": event["turn"] + 1, "reply": input("Customer: ")}
        event = client.post(endpoint, json=body).raise_for_status().json()
    if event["message"]:
        print(event["message"])
    print(f"Result: {event['outcome']} | Route: {event['route']}")
    decision = event["context"]["decision"]
    print(decision["reason"])
    if "refill" in decision:
        print(decision["refill"]["reason"])
    print("Tomorrow's confirmed visits")
    for row in client.get("/schedule").raise_for_status().json():
        print(row["technician"], row["slot_start"][:5], row["customer"], row["appliance"])
    print(f"History: {client.base_url}calls/{event['call_id']}")


if __name__ == "__main__":
    try:
        with httpx.Client(base_url="http://127.0.0.1:8000/", timeout=15) as api:
            simulate(api)
    except httpx.HTTPStatusError as exc:
        print(exc.response.json()["detail"])
    except httpx.RequestError:
        print("Cannot reach the API. Start Uvicorn on port 8000 and try again.")
    except ValueError:
        print("Enter a visit number from the list.")
