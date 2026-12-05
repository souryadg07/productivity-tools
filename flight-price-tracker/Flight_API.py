test = True

if False:
    # flight_api.py
    import requests
    import os
    from dotenv import load_dotenv

    load_dotenv()

    TEQUILA_API_KEY = os.getenv("TEQUILA_API_KEY")
    BASE_URL = "https://api.tequila.kiwi.com/v2/search"

    def get_flight_price(src: str, dest: str, date: str) -> float:
        headers = {
            "apikey": TEQUILA_API_KEY
        }
        params = {
            "fly_from": src,
            "fly_to": dest,
            "date_from": date,
            "date_to": date,
            "limit": 1,
            "curr": "INR"
        }

        response = requests.get(BASE_URL, headers=headers, params=params)
        if response.status_code != 200:
            raise Exception(f"API call failed: {response.status_code} {response.text}")

        data = response.json()
        if not data.get("data"):
            raise Exception("No flight data available.")

        return data["data"][0]["price"]

if test:
    # mock_flight_api.py
    import random

    def get_flight_price(src: str, dest: str, date: str) -> float:
        """
        Mock function to simulate changing flight prices.
        """
        # Simulate a random price between 4000 and 8000
        price = round(random.uniform(4000, 8000), 2)
        print(f"[Mock] Fetched price for {src} -> {dest} on {date}: ₹{price}")
        return price