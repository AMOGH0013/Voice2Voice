from fastapi import FastAPI, WebSocket, Query
from fastapi.middleware.cors import CORSMiddleware
from starlette.websockets import WebSocketState
import whisper
import subprocess
import json
import asyncio
from TTS.api import TTS
import re
import jwt
from config import SECRET_KEY, ALGORITHM
from auth import router as auth_router
from models import SessionLocal, User
import math
import wave

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],  # Allow Next.js frontend
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include authentication routes
app.include_router(auth_router)

@app.get("/")
def home():
    return {"message": "Welcome to the Authentication API & Voice Assistant"}

def remove_emojis(text: str) -> str:
    emoji_pattern = re.compile("[" 
                               u"\U0001F600-\U0001F64F"
                               u"\U0001F300-\U0001F5FF"
                               u"\U0001F680-\U0001F6FF"
                               u"\U0001F1E0-\U0001F1FF"
                               "]+", flags=re.UNICODE)
    return emoji_pattern.sub(r'', text)

def clean_text_for_tts(text: str) -> str:
    text = remove_emojis(text)
    text = text.replace('*', '')
    return text.strip()

def get_audio_duration(file_path: str) -> float:
    with wave.open(file_path, 'rb') as wf:
        frames = wf.getnframes()
        rate = wf.getframerate()
        duration = frames / float(rate)
        return duration

# Load Whisper model
whisper_model = whisper.load_model("small")

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, token: str = Query(None)):
    # Validate token from query parameter
    if not token:
        await websocket.close(code=403)
        return
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username = payload.get("sub")
        if not username:
            await websocket.close(code=403)
            return
    except Exception:
        await websocket.close(code=403)
        return

    db = SessionLocal()
    user = db.query(User).filter(User.username == username).first()
    if not user:
        await websocket.close(code=403)
        return

    await websocket.accept()
    print(f"Client connected: {username}")

    try:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.receive":
                # AUDIO BRANCH: Deduct 10 credits per audio request
                if "bytes" in message:
                    data = message["bytes"]
                    print(f"Received audio data: {len(data)} bytes")
                    
                    # Save audio to file
                    audio_path = "received_audio.wav"
                    with open(audio_path, "wb") as f:
                        f.write(data)
                    
                    # Transcribe audio using Whisper
                    result = whisper_model.transcribe(audio_path)
                    transcribed_text = result["text"].strip()
                    print(f"Transcribed text: {transcribed_text}")
                    
                    # Get AI response using DeepSeek
                    process = subprocess.run(
                        ["ollama", "run", "deepseek-r1", transcribed_text],
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        text=True,
                        encoding="utf-8",
                    )
                    deepseek_response = process.stdout.strip()
                    print(f"DeepSeek Response (audio): {deepseek_response}")
                    
                    clean_response = clean_text_for_tts(deepseek_response)
                    if not clean_response:
                        clean_response = deepseek_response
                    
                    tts = TTS(
                        model_name="tts_models/en/ljspeech/tacotron2-DDC",
                        vocoder_path="vocoder_models/en/ljspeech/hifigan_v2"
                    )
                    output_audio_path = "output.wav"
                    tts.tts_to_file(text=clean_response, file_path=output_audio_path)
                    
                    # Deduct 10 credits for audio request
                    if user.credits < 10:
                        await websocket.send_text(json.dumps({"error": "Insufficient credits. Please top up.", "credits": user.credits}))
                        continue
                    else:
                        user.credits -= 10
                        db.commit()
                        print(f"User {username} new credits balance: {user.credits}")
                    
                    response_json = {
                        "type": "audio",
                        "response": deepseek_response,
                        "credits": user.credits
                    }
                    await websocket.send_text(json.dumps(response_json))
                    with open(output_audio_path, "rb") as audio_file:
                        audio_bytes = audio_file.read()
                    await websocket.send_bytes(audio_bytes)
                
                # TEXT BRANCH: Deduct 5 credits for text request
                elif "text" in message:
                    text_data = message["text"]
                    print(f"Received text data: {text_data}")
                    
                    user_text = ""
                    try:
                        parsed = json.loads(text_data)
                        user_text = parsed.get("text", "").strip()
                    except Exception:
                        user_text = text_data.strip()
                    
                    if user_text:
                        process = subprocess.run(
                            ["ollama", "run", "deepseek-r1", user_text],
                            stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE,
                            text=True,
                            encoding="utf-8",
                        )
                        deepseek_response = process.stdout.strip()
                        print(f"DeepSeek Response (text): {deepseek_response}")
                        
                        clean_response = clean_text_for_tts(deepseek_response)
                        if not clean_response:
                            clean_response = deepseek_response
                        
                        tts = TTS(
                            model_name="tts_models/en/ljspeech/tacotron2-DDC",
                            vocoder_path="vocoder_models/en/ljspeech/hifigan_v2"
                        )
                        output_audio_path = "output.wav"
                        tts.tts_to_file(text=clean_response, file_path=output_audio_path)
                        
                    
                        if user.credits < 5:
                            await websocket.send_text(json.dumps({"error": "Insufficient credits. Please top up.", "credits": user.credits}))
                            continue
                        else:
                            user.credits -= 5
                            db.commit()
                            print(f"User {username} new credits balance: {user.credits}")
                        
                        response_json = {
                            "type": "text",
                            "response": deepseek_response,
                            "credits": user.credits
                        }
                        await websocket.send_text(json.dumps(response_json))
                        with open(output_audio_path, "rb") as audio_file:
                            audio_bytes = audio_file.read()
                        await websocket.send_bytes(audio_bytes)
    except Exception as e:
        print(f"Error in WebSocket: {e}")
    finally:
        db.close()
        if websocket.client_state != WebSocketState.DISCONNECTED:
            await websocket.close()
        print("WebSocket closed.")
