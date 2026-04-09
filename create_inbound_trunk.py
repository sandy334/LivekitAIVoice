"""
Creates a LiveKit Inbound SIP Trunk + Dispatch Rule
so LiveKit can receive SIP calls from Plivo and route them to the agent.
"""
import asyncio
import os
import certifi

os.environ['SSL_CERT_FILE'] = certifi.where()

from dotenv import load_dotenv
from livekit import api
from livekit.protocol.sip import (
    CreateSIPInboundTrunkRequest,
    SIPInboundTrunkInfo,
    CreateSIPDispatchRuleRequest,
    SIPDispatchRule,
    SIPDispatchRuleIndividual,
)

load_dotenv(".env")


async def main():
    url = os.getenv("LIVEKIT_URL")
    key = os.getenv("LIVEKIT_API_KEY")
    secret = os.getenv("LIVEKIT_API_SECRET")

    if not (url and key and secret):
        print("Error: Missing LiveKit credentials")
        return

    lkapi = api.LiveKitAPI(url=url, api_key=key, api_secret=secret)

    try:
        # Step 1: Create Inbound SIP Trunk (accepts calls from Plivo)
        print("Creating Inbound SIP Trunk...")
        trunk_info = SIPInboundTrunkInfo(
            name="Plivo Inbound",
            numbers=[os.getenv("PLIVO_PHONE_NUMBER", "+918035317004")],
        )
        trunk = await lkapi.sip.create_inbound_trunk(
            CreateSIPInboundTrunkRequest(trunk=trunk_info)
        )
        print(f"Inbound Trunk ID: {trunk.sip_trunk_id}")

        # Step 2: Create Dispatch Rule (routes incoming SIP calls to the agent)
        print("Creating SIP Dispatch Rule...")
        dispatch_rule = await lkapi.sip.create_dispatch_rule(
            CreateSIPDispatchRuleRequest(
                rule=SIPDispatchRule(
                    dispatch_rule_individual=SIPDispatchRuleIndividual(
                        room_prefix="call-",
                    ),
                ),
                trunk_ids=[trunk.sip_trunk_id],
            )
        )
        print(f"Dispatch Rule ID: {dispatch_rule.sip_dispatch_rule_id}")

        print("\nSetup complete! LiveKit can now receive SIP calls from Plivo.")

    except Exception as e:
        print(f"Error: {e}")
    finally:
        await lkapi.aclose()


if __name__ == "__main__":
    asyncio.run(main())
