import asyncio
import os
from dotenv import load_dotenv
from livekit import api

# Load environment variables
load_dotenv(".env")

async def main():
    # Initialize LiveKit API
    # Credentials (LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET) are auto-loaded from .env
    lkapi = api.LiveKitAPI()
    sip = lkapi.sip

    trunk_id = os.getenv("PLIVO_SIP_TRUNK_ID")
    auth_id = os.getenv("PLIVO_AUTH_ID")
    auth_token = os.getenv("PLIVO_AUTH_TOKEN")
    number = os.getenv("PLIVO_PHONE_NUMBER")
    address = os.getenv("PLIVO_SIP_DOMAIN", "phone.plivo.com")

    if not trunk_id:
        print("Error: PLIVO_SIP_TRUNK_ID not found in .env")
        print("Run 'python create_trunk.py' first to create a trunk.")
        return

    print(f"Updating SIP Trunk: {trunk_id}")
    print(f"  Address: {address}")
    print(f"  Auth ID: {auth_id}")
    print(f"  Numbers: [{number}]")

    try:
        # Update the trunk with the correct credentials and settings
        await sip.update_outbound_trunk_fields(
            trunk_id,
            address=address,
            auth_username=auth_id,
            auth_password=auth_token,
            numbers=[number] if number else [],
        )
        print("\n✅ SIP Trunk updated successfully!")

    except Exception as e:
        print(f"\n❌ Failed to update trunk: {e}")
    finally:
        await lkapi.aclose()

if __name__ == "__main__":
    asyncio.run(main())
