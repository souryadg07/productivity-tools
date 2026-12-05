# sms_sender.py

from twilio.rest import Client
from dotenv import load_dotenv
import os

load_dotenv()

# Add your Twilio credentials to a .env file in this folder (see .env.example):
#   TWILIO_ACCOUNT_SID   - your Twilio Account SID
#   TWILIO_AUTH_TOKEN    - your Twilio Auth Token
#   TWILIO_PHONE_NUMBER  - your Twilio phone number (sender)
#   USER_PHONE_NUMBER    - the phone number that receives the alerts
# Never put the real values in this file.
account_sid = os.getenv("TWILIO_ACCOUNT_SID")
auth_token = os.getenv("TWILIO_AUTH_TOKEN")
from_number = os.getenv("TWILIO_PHONE_NUMBER")
to_number = os.getenv("USER_PHONE_NUMBER")

if not all([account_sid, auth_token, from_number, to_number]):
    raise ValueError("Missing environment variables for Twilio configuration.")

def send_sms(message):
    client = Client(account_sid, auth_token)
    message = client.messages.create(
        body=message,
        from_=from_number,
        to=to_number
    )
    print(f"SMS sent: {message.sid}")
