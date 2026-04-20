import os
import certifi

# Fix for macOS SSL Certificate errors - MUST be before other imports
os.environ['SSL_CERT_FILE'] = certifi.where()

import logging
import json
from datetime import datetime
from dotenv import load_dotenv

from livekit import agents, api
from livekit.agents import AgentSession, Agent, RoomInputOptions
from livekit.plugins import (
    openai,
    cartesia,
    deepgram,
    noise_cancellation,
    silero,
    sarvam,
)
from livekit.agents import llm
from typing import Annotated, Optional, AsyncIterable, AsyncGenerator
import livekit.rtc as rtc
import re

# Load environment variables
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), override=True)

# Configure logging — append mode so child process logs aren't overwritten
logging.basicConfig(
    level=logging.INFO,
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("c:/Users/amaan/NewStack/LivekitAIVoice/agent_debug.log", mode="a"),
    ],
    force=True,
)
logger = logging.getLogger("outbound-agent")

import config

# TRUNK ID - Now loaded from config.py
# You can find this by running 'python setup_trunk.py --list' or checking LiveKit Dashboard 


def _build_tts(config_provider: str = None, config_voice: str = None):
    """Configure the Text-to-Speech provider based on env vars or dynamic config."""
    # Priority: Config > Env Var > Default
    provider = (config_provider or os.getenv("TTS_PROVIDER", config.DEFAULT_TTS_PROVIDER)).lower()
    logger.warning(f"[TTS SELECTION] config_provider={config_provider!r} env={os.getenv('TTS_PROVIDER')!r} default={config.DEFAULT_TTS_PROVIDER!r} -> {provider!r}")
    
    # If using Sarvam Voice names, force Sarvam provider
    if config_voice in ["pooja", "ritu", "simran", "kavya", "ishita", "shreya", "neha", "priya", "roopa", "shubh", "rahul", "amit", "rohan", "dev", "manan", "sumit", "aditya", "kabir", "varun", "ratan", "aayan", "ashutosh", "advait", "amelia", "sophia"]:
        provider = "sarvam"

    if provider == "cartesia":
        logger.info("Using Cartesia TTS")
        model = os.getenv("CARTESIA_TTS_MODEL", config.CARTESIA_MODEL)
        voice = os.getenv("CARTESIA_TTS_VOICE", config.CARTESIA_VOICE)
        return cartesia.TTS(model=model, voice=voice)
    
    if provider == "sarvam":
        model = os.getenv("SARVAM_TTS_MODEL", config.SARVAM_MODEL)
        voice = config_voice or config.DEFAULT_TTS_VOICE
        language = config.SARVAM_LANGUAGE
        logger.warning(f"[SARVAM TTS] speaker={voice!r} model={model!r} language={language!r}")
        return sarvam.TTS(model=model, speaker=voice, target_language_code=language, enable_preprocessing=True)

    if provider == "deepgram":
        logger.info("Using Deepgram TTS")
        model = os.getenv("DEEPGRAM_TTS_MODEL", "aura-asteria-en")
        return deepgram.TTS(model=model)

    # Default to OpenAI
    logger.info(f"Using OpenAI TTS (Voice: {config_voice})")
    model = os.getenv("OPENAI_TTS_MODEL", "tts-1")
    voice = config_voice or os.getenv("OPENAI_TTS_VOICE", config.DEFAULT_TTS_VOICE)
    return openai.TTS(model=model, voice=voice)


def _build_llm(config_provider: str = None):
    """Configure the LLM provider based on config or env vars."""
    provider = (config_provider or os.getenv("LLM_PROVIDER", config.DEFAULT_LLM_PROVIDER)).lower()

    if provider == "groq":
        logger.info("Using Groq LLM")
        return openai.LLM(
            base_url="https://api.groq.com/openai/v1",
            api_key=os.getenv("GROQ_API_KEY"),
            model=os.getenv("GROQ_MODEL", config.GROQ_MODEL),
            temperature=float(os.getenv("GROQ_TEMPERATURE", str(config.GROQ_TEMPERATURE))),
        )
    
    # Default to OpenAI
    logger.info("Using OpenAI LLM")
    return openai.LLM(model=config.DEFAULT_LLM_MODEL)



# Patterns that indicate the LLM is hallucinating tool-call syntax as plain text.
# These get stripped from the text stream before it reaches TTS so they're never spoken aloud.
_TOOL_LEAK_PATTERNS = [
    re.compile(r"<\s*tool[_\s]*call\s*>.*?(?:<\s*/\s*tool[_\s]*call\s*>|$)", re.IGNORECASE | re.DOTALL),
    re.compile(r"<\s*function[_\s]*call\s*>.*?(?:<\s*/\s*function[_\s]*call\s*>|$)", re.IGNORECASE | re.DOTALL),
    re.compile(r"<\|.*?\|>", re.DOTALL),
    re.compile(r"≤\s*function.*?(?:≥|$)", re.DOTALL),
    re.compile(r"<\s*function.*?(?:>|$)", re.DOTALL),
    # Strip any sentence that names the hang_up tool
    re.compile(r"[^.!?]*\bhang[_\s]?up\b[^.!?]*[.!?]?", re.IGNORECASE),
    re.compile(r"[^.!?]*\bfunction\s+call\b[^.!?]*[.!?]?", re.IGNORECASE),
    # JSON-ish tool call fragments
    re.compile(r"\{[^{}]*?[\"']name[\"']\s*:\s*[\"']hang_up[\"'][^{}]*?\}", re.IGNORECASE | re.DOTALL),
]


def _sanitize_text(text: str) -> str:
    """Strip any leaked tool-call syntax so it isn't spoken by TTS."""
    cleaned = text
    for pat in _TOOL_LEAK_PATTERNS:
        cleaned = pat.sub("", cleaned)
    return cleaned.strip()


class BreakBagAssistant(Agent):
    """
    Ayra - BreakBag Holidays AI Voice Agent.
    """
    def __init__(self, system_prompt: str, tts_instance, ctx: agents.JobContext, phone_number: str = None) -> None:
        super().__init__(
            instructions=system_prompt,
            tts=tts_instance,
        )
        self._ctx = ctx
        self._phone_number = phone_number
        self._transcript: list[dict] = []  # for call summary
        self._hangup_reason: str | None = None

    async def tts_node(self, text, model_settings):
        """Override TTS pipeline to strip leaked tool-call text and deduplicate sentences before synthesis."""
        async def filtered_text():
            buffer = ""
            last_sentence = ""
            async for chunk in text:
                buffer += chunk
                # Flush at sentence boundaries to maintain low latency
                while True:
                    match = re.search(r"[.!?]\s+", buffer)
                    if not match:
                        break
                    sentence = buffer[: match.end()]
                    buffer = buffer[match.end():]
                    cleaned = _sanitize_text(sentence)
                    if cleaned and cleaned.strip() != last_sentence.strip():
                        last_sentence = cleaned
                        yield cleaned + " "
            # Final flush
            if buffer:
                cleaned = _sanitize_text(buffer)
                if cleaned and cleaned.strip() != last_sentence.strip():
                    yield cleaned

        async for frame in super().tts_node(filtered_text(), model_settings):
            yield frame

    @llm.function_tool(description="Use this ONLY after you have finished talking. You MUST pass the warm goodbye message as `goodbye_message` — the system will speak it aloud and then end the call. The goodbye MUST reference the callback time and departure date (or that the expert will help decide it) and include a sign-off. Only call this when ALL goals are done (callback time + departure date collected), OR user said bye/not interested, OR voicemail detected.")
    async def hang_up(self, reason: str, goodbye_message: str):
        """End the call after speaking the goodbye.

        Args:
            reason: One of 'Task Completed', 'User Not Interested', 'User Said Bye', 'Wrong Number', 'Voicemail Reached', 'Abusive User'
            goodbye_message: The full warm closing line to speak aloud before hanging up.
        """
        logger.info(f"hang_up called - Reason: {reason} | Goodbye: {goodbye_message!r} | Phone: {self._phone_number}")
        self._hangup_reason = reason

        async def speak_then_hangup():
            import asyncio
            try:
                handle = await self.session.say(goodbye_message, allow_interruptions=False)
                await handle.wait_for_playout()
            except Exception as e:
                logger.error(f"Failed to speak goodbye: {e}")
                await asyncio.sleep(6)
            try:
                await self._ctx.api.room.delete_room(
                    api.DeleteRoomRequest(room=self._ctx.room.name)
                )
                logger.info(f"Room {self._ctx.room.name} deleted")
            except Exception as e:
                logger.error(f"Failed to delete room: {e}")

        import asyncio
        asyncio.create_task(speak_then_hangup())
        return "Goodbye spoken, call ending."




async def entrypoint(ctx: agents.JobContext):
    """
    Main entrypoint for the agent.
    
    For outbound calls:
    1. Checks for 'phone_number' in the job metadata.
    2. Connects to the room.
    3. Initiates the SIP call to the phone number.
    4. Waits for answer before speaking.
    """
    logger.info(f"Connecting to room: {ctx.room.name}")
    
    # parse the phone number AND config from the metadata
    phone_number = None
    config_dict = {}
    
    # Check Job Metadata (Legacy/Dispatch)
    try:
        if ctx.job.metadata:
            data = json.loads(ctx.job.metadata)
            phone_number = data.get("phone_number")
            config_dict = data
    except Exception:
        pass
        
    # Check Room Metadata (Dashboard/Route.ts) - Overrides Job Metadata if present
    try:
        if ctx.room.metadata:
            data = json.loads(ctx.room.metadata)
            if data.get("phone_number"):
                phone_number = data.get("phone_number")
            config_dict.update(data) # Merge configs
    except Exception:
        logger.warning("No valid JSON metadata found in Room.")

    # Build lead details from metadata for the prompt
    lead = dict(config.DEFAULT_LEAD)
    if config_dict.get("full_name"):
        lead["full_name"] = config_dict["full_name"]
    if config_dict.get("first_name"):
        lead["first_name"] = config_dict["first_name"]
    if config_dict.get("destination"):
        lead["destination"] = config_dict["destination"]
    if config_dict.get("city"):
        lead["city"] = config_dict["city"]
    if config_dict.get("trip_type"):
        lead["trip_type"] = config_dict["trip_type"]
    if config_dict.get("pax"):
        lead["pax"] = config_dict["pax"]
    if phone_number:
        lead["phone"] = phone_number

    # Build the system prompt with lead details
    system_prompt = config.build_system_prompt(lead)
    logger.info(f"Lead: {lead.get('first_name')} - {lead.get('destination')}")


    # Build TTS based on config
    the_tts = _build_tts(config_dict.get("tts_provider"), config_dict.get("tts_voice"))
    logger.info(f"[TTS CONFIG] TTS created successfully: {type(the_tts).__name__}")

    session = AgentSession(
        vad=silero.VAD.load(),
        stt=deepgram.STT(model=config.STT_MODEL, language=config.STT_LANGUAGE),
        llm=_build_llm(config_dict.get("model_provider")),
        tts=the_tts,
        preemptive_generation=True,
    )

    assistant = BreakBagAssistant(
        system_prompt=system_prompt,
        tts_instance=the_tts,
        ctx=ctx,
        phone_number=phone_number,
    )

    # Capture transcript for the call summary
    call_started_at = datetime.now()

    @session.on("conversation_item_added")
    def _on_item(event):
        try:
            item = event.item
            role = getattr(item, "role", "unknown")
            content = getattr(item, "text_content", None) or ""
            if content:
                assistant._transcript.append({
                    "role": role,
                    "text": content,
                    "ts": datetime.now().isoformat(timespec="seconds"),
                })
        except Exception as e:
            logger.error(f"Failed to capture transcript item: {e}")

    async def _write_call_summary():
        ended_at = datetime.now()
        duration_s = (ended_at - call_started_at).total_seconds()
        summary_dir = "c:/Users/amaan/NewStack/LivekitAIVoice/call_summaries"
        os.makedirs(summary_dir, exist_ok=True)
        fname = f"{summary_dir}/call_{call_started_at.strftime('%Y%m%d_%H%M%S')}_{phone_number or 'unknown'}.txt"
        try:
            with open(fname, "w", encoding="utf-8") as f:
                f.write("=" * 60 + "\n")
                f.write("BREAKBAG HOLIDAYS — CALL SESSION SUMMARY\n")
                f.write("=" * 60 + "\n\n")
                f.write(f"Lead:        {lead.get('full_name', 'Unknown')}\n")
                f.write(f"First Name:  {lead.get('first_name', 'N/A')}\n")
                f.write(f"Phone:       {phone_number or 'N/A'}\n")
                f.write(f"Destination: {lead.get('destination', 'N/A')}\n")
                f.write(f"City:        {lead.get('city', 'N/A')}\n")
                f.write(f"Travelers:   {lead.get('pax', 'N/A')}\n")
                f.write(f"Call Time:   {call_started_at.strftime('%I:%M %p (%b %d, %Y)')}\n")
                f.write(f"Duration:    ~{int(duration_s)} seconds\n")
                f.write(f"Outcome:     {assistant._hangup_reason or 'User Disconnected'}\n")
                f.write("\n" + "-" * 60 + "\n")
                f.write("TRANSCRIPT\n")
                f.write("-" * 60 + "\n")
                if assistant._transcript:
                    for entry in assistant._transcript:
                        speaker = "Agent" if entry["role"] == "assistant" else "User"
                        f.write(f"\n[{entry['ts']}] {speaker}:\n  {entry['text']}\n")
                else:
                    f.write("\n(No transcript captured)\n")
                f.write("\n" + "=" * 60 + "\n")
            logger.info(f"Call summary saved: {fname}")
        except Exception as e:
            logger.error(f"Failed to write call summary: {e}")

    ctx.add_shutdown_callback(_write_call_summary)

    # Start the session
    await session.start(
        room=ctx.room,
        agent=assistant,
        room_input_options=RoomInputOptions(
            noise_cancellation=noise_cancellation.BVCTelephony(),
            close_on_disconnect=True,
        ),
    )

    # Logic to dial out:
    # 1. If 'phone_number' is present, we MIGHT need to dial.
    # 2. Check if a SIP participant is already in the room (Dashboard dispatch case).
    
    should_dial = False
    if phone_number:
        # Check if any remote participant looks like our user (sip_PHONE)
        user_already_here = False
        for p in ctx.room.remote_participants.values():
            if f"sip_{phone_number}" in p.identity or "sip_" in p.identity:
                user_already_here = True
                break
        
        if not user_already_here:
            should_dial = True
            logger.info("User not in room. Agent will initiate dial-out.")
        else:
            logger.info("User already in room (Dashboard dispatched). output Only generated greeting.")

    if should_dial:
        logger.info(f"Initiating outbound SIP call to {phone_number}...")
        try:
            # Create a SIP participant to dial out
            # This effectively "calls" the phone number and brings them into this room
            # --- CONNECTING TO THE PHONE NETWORK ---
            # This step actually "dials" the number using Plivo (SIP Trunk).
            # It invites the phone number into this digital room.
            await ctx.api.sip.create_sip_participant(
                api.CreateSIPParticipantRequest(
                    room_name=ctx.room.name,
                    sip_trunk_id=config.SIP_TRUNK_ID,
                    sip_call_to=phone_number,
                    participant_identity=f"sip_{phone_number}", # Unique ID for the SIP user
                    wait_until_answered=True, # Important: Wait for pickup before continuing
                )
            )
            logger.info("Call answered! Agent is now listening.")
            
            # Note: We do NOT generate an initial reply here immediately.
            # Usually for outbound, we want to hear "Hello?" from the user first,
            # OR we can speak immediately. 
            # If you want the agent to speak first, uncomment the lines below:
            
            await session.generate_reply(
                instructions=config.INITIAL_GREETING
            )
            
        except Exception as e:
            logger.error(f"Failed to place outbound call: {e}")
            # Ensure we clean up if the call fails
            ctx.shutdown()
    else:
        # Fallback for inbound calls (if this agent is used for that) OR Dashboard calls where user is already there
        logger.info("Detecting if we should greet...")
        # Give a small delay for audio to stabilize if user just joined
        await session.generate_reply(instructions=config.fallback_greeting)


if __name__ == "__main__":
    # The agent name "outbound-caller" is used by the dispatch script to find this worker
    # num_idle_processes=0 forces job execution in main process (matches dev mode behavior)
    # This is required because subprocess job execution causes TTS audio to be replaced
    # with a different TTS in production mode.
    agents.cli.run_app(
        agents.WorkerOptions(
            entrypoint_fnc=entrypoint,
            agent_name="outbound-caller",
        )
    )
