# test_price_tracker.py
import sys
import os

# Add the project root directory to sys.path
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from price_tracker import record_price, check_price_anomaly
from datetime import datetime
import random

# Simulate a new fetch
current_price = round(random.uniform(5000, 8000), 2)
today = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

# Record today's price
record_price(today, current_price)

# Check for anomaly
if check_price_anomaly():
    print("📉 Significant price change detected! Trigger SMS alert!")
else:
    print("✅ No significant change.")
