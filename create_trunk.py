import asyncio
import os
import certifi

# Fix SSL on macOS
os.environ['SSL_CERT_FILE'] = certifi.where()

from dotenv import load_dotenv
from livekit import api
from livekit.protocol.sip import CreateSIPOutboundTrunkRequest, SIPOutboundTrunkInfo

load_dotenv(".env")

async def main():
    print("Connecting to LiveKit API...")
    url = os.getenv("LIVEKIT_URL")
    key = os.getenv("LIVEKIT_API_KEY")
    secret = os.getenv("LIVEKIT_API_SECRET")

    # Plivo SIP Credentials
    auth_id = os.getenv("PLIVO_AUTH_ID")
    auth_token = os.getenv("PLIVO_AUTH_TOKEN")
    number = os.getenv("PLIVO_PHONE_NUMBER")
    sip_address = os.getenv("PLIVO_SIP_DOMAIN", "phone.plivo.com")

    if not (url and key and secret):
        print("Error: Missing LiveKit credentials")
        return

    if not (auth_id and auth_token):
        print("Error: Missing Plivo credentials (PLIVO_AUTH_ID, PLIVO_AUTH_TOKEN)")
        return

    lkapi = api.LiveKitAPI(url=url, api_key=key, api_secret=secret)

    try:
        print(f"Creating SIP Trunk for Plivo ({sip_address})...")

        trunk_info = SIPOutboundTrunkInfo(
            name="Plivo Trunk",
            address=sip_address,
            auth_username=auth_id,
            auth_password=auth_token,
            numbers=[number] if number else [],
        )

        request = CreateSIPOutboundTrunkRequest(trunk=trunk_info)

        trunk = await lkapi.sip.create_outbound_trunk(request)

        print("\n✅ SIP Trunk Created Successfully!")
        print(f"Trunk ID: {trunk.sip_trunk_id}")
        print(f"Name: {trunk.name}")
        print(f"Numbers: {trunk.numbers}")
        print(f"\nAdd this to your .env file:")
        print(f"PLIVO_SIP_TRUNK_ID={trunk.sip_trunk_id}")

    except Exception as e:
        print(f"\n❌ Error creating trunk: {e}")
    finally:
        await lkapi.aclose()

if __name__ == "__main__":
    asyncio.run(main())
