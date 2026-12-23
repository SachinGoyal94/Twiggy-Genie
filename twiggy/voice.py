"""ElevenLabs transport. Recordings stay in memory for one request."""
import re

import httpx
from fastapi import HTTPException, Request, Response

MAX_BYTES = 3 * 1024 * 1024
FORMATS = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "mp4",
           "audio/wav": "wav", "audio/mpeg": "mp3"}

# Hindi numbers below 100 are irregular. Spell prices and ETAs out before TTS.
NUMBERS = """शून्य एक दो तीन चार पाँच छह सात आठ नौ
दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस
बीस इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस
तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस
चालीस इकतालीस बयालीस तैंतालीस चवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास
पचास इक्यावन बावन तिरपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ
साठ इकसठ बासठ तिरसठ चौंसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर
सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उन्नासी
अस्सी इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी
नब्बे इक्यानवे बानवे तिरानवे चौरानवे पचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे""".split()


def hindi_number(n):
    for scale, unit in ((100000, "लाख"), (1000, "हज़ार"), (100, "सौ")):
        if n >= scale:
            count, remainder = divmod(n, scale)
            suffix = " " + hindi_number(remainder) if remainder else ""
            return f"{hindi_number(count)} {unit}{suffix}"
    return NUMBERS[n]


def spoken_text(reply):
    hindi = bool(re.search("[ऀ-ॿ]", reply))
    text = reply.replace(" × ", " ").replace(" (Regular)", "")
    text = re.sub(r"₹(\d+)", r"\1 रुपये" if hindi else r"\1 rupees", text)
    if hindi:
        text = re.sub(r"\d+", lambda m: hindi_number(int(m.group())), text)
    return text, "hi" if hindi else "en"


async def eleven(settings, path, **kwargs):
    if not settings.elevenlabs_api_key:
        raise HTTPException(503, "Voice is unavailable. Please type your request.")
    try:
        async with httpx.AsyncClient(timeout=25) as client:
            response = await client.post(
                "https://api.elevenlabs.io/v1/" + path,
                headers={"xi-api-key": settings.elevenlabs_api_key}, **kwargs)
    except httpx.HTTPError:
        raise HTTPException(502, "Voice service timed out. Please try again.") from None
    if response.status_code in (402, 429):
        raise HTTPException(429, "Voice limit reached. You can continue by typing.")
    if not response.is_success:
        raise HTTPException(502, "Voice service unavailable. Please try again.")
    return response


async def transcribe(request: Request, settings):
    mime = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if mime not in FORMATS:
        raise HTTPException(415, "Unsupported recording format.")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_BYTES:
            raise HTTPException(413, "Please send a shorter recording.")
        data.extend(chunk)
    if not data:
        raise HTTPException(422, "The recording was empty.")
    response = await eleven(settings, "speech-to-text",
                            files={"file": ("speech." + FORMATS[mime], bytes(data), mime)},
                            data={"model_id": "scribe_v2", "tag_audio_events": "false"})
    text = response.json().get("text", "").strip()
    if not text or len(text) > 800:
        raise HTTPException(422, "Please try a shorter, clearer recording.")
    return {"text": text}


async def speak(settings, reply):
    text, language = spoken_text(reply)
    response = await eleven(settings, "text-to-speech/" + settings.elevenlabs_voice_id,
                            json={"text": text, "model_id": "eleven_multilingual_v2",
                                  "language_code": language})
    return Response(response.content, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})
