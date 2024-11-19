import os
import whisper
from telegram import Update
from telegram.ext import ContextTypes

# Load Whisper model (choose from "tiny", "base", "small", "medium", or "large")
model = whisper.load_model("turbo")

# Function to transcribe voice message (for both auto and command trigger)
async def transcribe_voice(update: Update, context: ContextTypes.DEFAULT_TYPE, message=None):
    # If message is provided, use it; otherwise, use the update message (for automatic handler)
    voice_message = message or update.message.voice

    # Download the voice message
    file = await context.bot.get_file(voice_message.file_id)
    file_path = f'{file.file_id}.oga'
    await file.download_to_drive(file_path)
    
    # Convert the audio format to WAV (required by Whisper)
    wav_path = file_path.replace(".oga", ".wav")
    os.system(f'ffmpeg -i {file_path} {wav_path}')
    os.remove(file_path)  # Clean up the original file after conversion

    # Transcribe the audio using the local Whisper model
    result = model.transcribe(wav_path)
    os.remove(wav_path)  # Clean up WAV file after processing

    # Send the transcription result
    transcript = result.get('text', 'Could not transcribe the audio.')
    await update.message.reply_text(transcript)

# Handler for the /transcribe command
async def transcribe_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Ensure the command is in reply to a voice message
    if not update.message.reply_to_message or not update.message.reply_to_message.voice:
        await update.message.reply_text("Please use /huh in reply to a voice message.")
        return
    
    # Transcribe the replied-to voice message
    await transcribe_voice(update, context, message=update.message.reply_to_message.voice)