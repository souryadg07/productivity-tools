# test_flight_api.py
import sys
import os

# Add the project root directory to sys.path
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from Flight_API import get_flight_price

src = "DEL"
dest = "CCU"
date = "29/08/2025"  # Format: DD/MM/YYYY

price = get_flight_price(src, dest, date)
print(f"Current price from {src} to {dest} on {date}: ₹{price}")