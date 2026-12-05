# main.py
import time
from datetime import datetime
from price_tracker import record_price, check_price_anomaly
from sms_sender import send_sms
from Flight_API import get_flight_price
import random

# Flight details
SOURCE = "DEL"
DESTINATION = "BOM"
FLIGHT_DATE = "2025-07-30"

if __name__ == "__main__":
    while True:
        try:
            # Step 1: Get the price
            price = get_flight_price(SOURCE, DESTINATION, FLIGHT_DATE)
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            # Step 2: Record the price
            record_price(now, price)

            # Step 3: Check anomaly
            anomaly, price_increased, price_decreased,latest_predicted = check_price_anomaly()
            if anomaly:
                if price_decreased:
                    send_sms(f"📉 Price dropped! New price for {SOURCE} → {DESTINATION} on {FLIGHT_DATE}: ₹{price} ### Predicted Price for this iteration : ₹{latest_predicted}")
                elif price_increased:
                    send_sms(f"📈 Price increased! New price for {SOURCE} → {DESTINATION} on {FLIGHT_DATE}: ₹{price} ### Predicted Price for this iteration : ₹{latest_predicted}")

            print("✅ Cycle complete. Sleeping for 1 hour...\n")
            time.sleep(65)  # Wait 1 hour before checking again
        except Exception as e:
            print(f"❌ Error occurred: {e}")
            break
