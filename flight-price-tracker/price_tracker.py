# price_tracker.py
import pandas as pd
from prophet import Prophet
from datetime import datetime
import os

DATA_PATH = os.path.join("data", "flight_prices.csv")
THRESHOLD = 500  # ₹ threshold for alert

def record_price(date_str: str, price: float):
    """
    Append the new price to the CSV file.
    """
    os.makedirs("data", exist_ok=True)

    new_entry = pd.DataFrame([{"ds": date_str, "y": price}])
    if os.path.exists(DATA_PATH):
        df = pd.read_csv(DATA_PATH)
        df = pd.concat([df, new_entry], ignore_index=True)
    else:
        df = new_entry

    df.to_csv(DATA_PATH, index=False)


# Train Prophet on existing data and check if price has changed significantly.
# Returns: True if price deviation exceeds threshold, else False.
def check_price_anomaly():
    if not os.path.exists(DATA_PATH):
        print("⛔ No historical data found.")
        return False, False, False, None

    df = pd.read_csv(DATA_PATH)

    if len(df) < 5:
        print("⚠️ Not enough data to forecast yet.")
        return False, False, False, None

    df.rename(columns={"ds": "ds", "y": "y"}, inplace=True)
    model = Prophet(daily_seasonality=True)
    model.fit(df)

    # Forecast 1 minute ahead
    future = model.make_future_dataframe(periods=1, freq='min')
    forecast = model.predict(future)

    latest_actual = df.iloc[-1]['y']
    latest_predicted = forecast.iloc[-1]['yhat']

    print(f"[DEBUG] Latest Actual: ₹{latest_actual:.2f}, Predicted: ₹{latest_predicted:.2f}")
    price_increased = False
    price_decreased = False

    if latest_actual - latest_predicted > THRESHOLD:
        price_increased = True
        return True, price_increased, price_decreased, latest_predicted
    elif latest_predicted - latest_actual > THRESHOLD:
        price_decreased = True
        return True, price_increased, price_decreased, latest_predicted

    return False, price_increased, price_decreased, latest_predicted

