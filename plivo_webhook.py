"""
Plivo Webhook Server
Serves the answer URL that bridges the PSTN call into a LiveKit room via SIP.
Run this BEFORE making calls. Expose via ngrok: ngrok http 5000
"""
import os
from flask import Flask, request, Response
from dotenv import load_dotenv

load_dotenv(".env")

app = Flask(__name__)

LIVEKIT_URL = os.getenv("LIVEKIT_URL", "").replace("wss://", "").replace("ws://", "")
# LiveKit Cloud SIP endpoint
LIVEKIT_SIP_HOST = LIVEKIT_URL.replace("livekit.cloud", "sip.livekit.cloud") if "livekit.cloud" in LIVEKIT_URL else LIVEKIT_URL


@app.route("/answer", methods=["GET", "POST"])
def answer():
    """Called by Plivo when the phone is answered (outbound calls). Bridges to LiveKit."""
    room_name = request.args.get("room", "default-room")
    from_number = os.getenv("PLIVO_PHONE_NUMBER", "+918035317004")
    sip_uri = f"sip:{room_name}@{LIVEKIT_SIP_HOST}"

    print(f"Outbound call -> bridging to LiveKit room: {room_name}")
    print(f"SIP URI: {sip_uri}")

    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Dial callerId="{from_number}">
        <User>{sip_uri}</User>
    </Dial>
</Response>"""

    return Response(xml, content_type="text/xml")


@app.route("/inbound", methods=["GET", "POST"])
def inbound():
    """Called by Plivo when someone calls your Plivo number. Bridges to LiveKit."""
    caller = request.args.get("From", request.form.get("From", "unknown"))
    import random
    room_name = f"inbound-{caller.replace('+', '')}-{random.randint(1000, 9999)}"
    sip_uri = f"sip:{room_name}@{LIVEKIT_SIP_HOST}"

    print(f"Inbound call from {caller} -> bridging to LiveKit room: {room_name}")
    print(f"SIP URI: {sip_uri}")

    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Dial>
        <User>{sip_uri}</User>
    </Dial>
</Response>"""

    return Response(xml, content_type="text/xml")


@app.route("/hangup", methods=["GET", "POST"])
def hangup():
    """Called by Plivo when the call ends."""
    print(f"Call ended. Status: {request.args.get('CallStatus', 'unknown')}")
    return Response("<Response></Response>", mimetype="application/xml")


if __name__ == "__main__":
    print(f"LiveKit SIP Host: {LIVEKIT_SIP_HOST}")
    print("Starting Plivo webhook server on port 5000...")
    print("Expose with: ngrok http 5000")
    app.run(host="0.0.0.0", port=5000, debug=True)
