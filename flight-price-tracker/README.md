✈️ Flight Price Tracker with Anomaly Alerts via SMS
This Python-based project tracks flight ticket prices (mocked or real APIs) and uses time series forecasting to predict future prices. When it detects a significant price anomaly (based on deviation from predicted values), it sends real-time SMS alerts to subscribed users using Twilio.

🔧 Features
🔁 Periodically fetches flight ticket prices (e.g., DEL → BOM).

📊 Uses Facebook Prophet to forecast prices.

🚨 Detects anomalies when the actual price deviates from the forecast by a defined threshold.

📩 Sends SMS alerts via Twilio API when sudden increases or drops in prices are detected.

🧪 Mock API support for testing and development.

🪵 Logging for debugging and observability.

🗂️ Project Structure
Flight_Price_Tracker/
├── data/
│   └── flight_prices.csv                # Historical/mock price data
│
├── test/
│   ├── data/
│   │   └── flight_prices.csv            # Test dataset
│   ├── Test_flight_api.py              # Unit tests for Flight_API
│   ├── Test_price_tracker.py           # Unit tests for price tracking logic
│   └── Test_sms_sender.py              # Unit tests for SMS alerts
│
├── .env                                 # Environment variables (Twilio, API keys, etc.)
├── Flight_API.py                        # Mock flight API to fetch ticket prices
├── main.py                              # Main entry point of the application
├── price_tracker.py                     # Forecasting, anomaly detection, and logic
├── sms_sender.py                        # Twilio-based SMS notification module
├── requirements.txt                     # Required Python packages
└── README.md                            # Project overview and instructions


Install requirements:

bash
Copy
Edit
pip install -r requirements.txt
Copy `.env.example` to `.env` and add your Twilio Account SID, Twilio Auth Token, Twilio phone number, the phone number that receives alerts, and your Tequila API key. Never commit `.env`.

Run the tracker:

bash
Copy
Edit
python main.py


📌 Note
Designed with a modular structure for easy extension (e.g., integrating real APIs, web dashboards, or Telegram bots).

Can be expanded into a full-scale airfare monitoring system.