"""
agents/travel/price_fetcher.py
───────────────────────────────
Fetches live online flight prices.
Production: Amadeus API
Dev/fallback: mock prices based on route distance heuristic
"""
import os
import random
from datetime import datetime


AMADEUS_CLIENT_ID     = os.getenv("AMADEUS_CLIENT_ID", "")
AMADEUS_CLIENT_SECRET = os.getenv("AMADEUS_CLIENT_SECRET", "")


def fetch_online_price(
    travel_from: str,
    travel_to: str,
    departure_date: str,
    return_date: str,
    travel_class: str = "economy",
    pax: int = 1,
) -> dict:
    """
    Returns:
        {
            price: float,
            source: str,
            currency: str,
            airline: str,
            flight_number: str,
            departure_time: str,
            arrival_time: str,
        }
    """
    if AMADEUS_CLIENT_ID and AMADEUS_CLIENT_SECRET:
        return _fetch_amadeus(
            travel_from, travel_to, departure_date, return_date, travel_class, pax
        )
    return _mock_price(travel_from, travel_to, travel_class)


def _fetch_amadeus(
    origin: str, destination: str,
    dep_date: str, ret_date: str,
    cabin: str, pax: int,
) -> dict:
    """Amadeus Flight Offers Search API v2."""
    try:
        import httpx

        # 1. Get access token
        token_resp = httpx.post(
            "https://test.api.amadeus.com/v1/security/oauth2/token",
            data={
                "grant_type":    "client_credentials",
                "client_id":     AMADEUS_CLIENT_ID,
                "client_secret": AMADEUS_CLIENT_SECRET,
            },
            timeout=10,
        )
        token = token_resp.json()["access_token"]

        cabin_map = {"economy": "ECONOMY", "business": "BUSINESS", "first": "FIRST"}

        # 2. Search flight offers
        resp = httpx.get(
            "https://test.api.amadeus.com/v2/shopping/flight-offers",
            headers={"Authorization": f"Bearer {token}"},
            params={
                "originLocationCode":      origin[:3].upper(),
                "destinationLocationCode": destination[:3].upper(),
                "departureDate":           dep_date,
                "returnDate":              ret_date,
                "adults":                  pax,
                "travelClass":             cabin_map.get(cabin, "ECONOMY"),
                "currencyCode":            "INR",
                "max":                     3,
            },
            timeout=15,
        )
        data = resp.json()

        if data.get("data"):
            offer      = data["data"][0]
            price      = float(offer["price"]["grandTotal"])
            itinerary  = offer["itineraries"][0]["segments"][0]
            return {
                "price":          price,
                "source":         "Amadeus",
                "currency":       "INR",
                "airline":        itinerary["carrierCode"],
                "flight_number":  itinerary["carrierCode"] + itinerary["number"],
                "departure_time": itinerary["departure"]["at"],
                "arrival_time":   itinerary["arrival"]["at"],
            }
    except Exception as e:
        print(f"[price_fetcher] Amadeus error: {e}")

    return _mock_price(origin, destination, cabin)


def _mock_price(origin: str, destination: str, cabin: str = "economy") -> dict:
    """
    Realistic mock prices for dev/testing.
    Based on domestic vs international detection.
    """
    international_keywords = [
        "dubai", "dxb", "london", "lhr", "singapore", "sin",
        "bangkok", "bkk", "new york", "jfk", "doha", "doh",
        "abu dhabi", "auh", "riyadh", "ruh", "muscat", "mct",
    ]

    combined = (origin + destination).lower()
    is_international = any(k in combined for k in international_keywords)

    base_ranges = {
        ("domestic",      "economy"):  (8_000,  25_000),
        ("domestic",      "business"): (18_000, 55_000),
        ("international", "economy"):  (25_000, 65_000),
        ("international", "business"): (60_000, 180_000),
        ("international", "first"):    (120_000, 350_000),
    }
    t_type = "international" if is_international else "domestic"
    lo, hi = base_ranges.get((t_type, cabin), (15_000, 40_000))

    # Deterministic seed so same route always returns same mock price
    seed = sum(ord(c) for c in (origin + destination).lower())
    rng  = random.Random(seed)
    price = rng.randint(lo, hi)

    airlines = ["Air India", "IndiGo", "Emirates", "SpiceJet", "Vistara", "Air Arabia"]
    airline  = airlines[seed % len(airlines)]

    return {
        "price":          float(price),
        "source":         "Mock (dev mode)",
        "currency":       "INR",
        "airline":        airline,
        "flight_number":  f"{airline[:2].upper()}{seed % 1000:03d}",
        "departure_time": "08:30",
        "arrival_time":   "11:45",
    }
