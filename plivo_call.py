"""
Make an outbound call using Plivo REST API.
Requires the webhook server (plivo_webhook.py) running and exposed via ngrok.

Usage:
    python plivo_call.py --to +918951377046 --webhook https://your-ngrok-url.ngrok-free.app
"""
import os
import argparse
import random
import plivo
from dotenv import load_dotenv

load_dotenv(".env")


def main():
    parser = argparse.ArgumentParser(description="Make an outbound call via Plivo REST API")
    parser.add_argument("--to", required=True, help="Phone number to call (e.g., +918951377046)")
    parser.add_argument("--webhook", required=True, help="Public ngrok URL for the webhook server")
    args = parser.parse_args()

    phone_number = args.to.strip()
    webhook_base = args.webhook.rstrip("/")

    if not phone_number.startswith("+"):
        print("Error: Phone number must start with '+' and country code.")
        return

    auth_id = os.getenv("PLIVO_AUTH_ID")
    auth_token = os.getenv("PLIVO_AUTH_TOKEN")
    from_number = os.getenv("PLIVO_PHONE_NUMBER")

    if not (auth_id and auth_token):
        print("Error: PLIVO_AUTH_ID and PLIVO_AUTH_TOKEN missing in .env")
        return

    if not from_number:
        print("Error: PLIVO_PHONE_NUMBER missing in .env")
        return

    room_name = f"call-{phone_number.replace('+', '')}-{random.randint(1000, 9999)}"
    answer_url = f"{webhook_base}/answer?room={room_name}"
    hangup_url = f"{webhook_base}/hangup"

    print(f"Calling {phone_number} from {from_number}")
    print(f"Room: {room_name}")
    print(f"Answer URL: {answer_url}")

    try:
        client = plivo.RestClient(auth_id, auth_token)
        call = client.calls.create(
            from_=from_number,
            to_=phone_number,
            answer_url=answer_url,
            answer_method="GET",
            hangup_url=hangup_url,
            hangup_method="GET",
        )
        print(f"\nCall dispatched!")
        print(f"Call UUID: {call.request_uuid}")
        print(f"\nMake sure agent.py is running: python agent.py dev")

    except plivo.exceptions.PlivoRestError as e:
        print(f"\nError: {e}")


if __name__ == "__main__":
    main()
