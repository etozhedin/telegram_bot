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
    user = update.message.reply_to_message.from_user if update.message.reply_to_message else update.message.from_user # Get the user who sent the original message
    user_name = user.first_name if user.first_name else user.username or "этот еблан"
    # Send the transcription resultа
    transcript = result.get('text', 'Could not transcribe the audio.')
    cust_message = f"Бля, {user_name} шлет войсы...\n вот кароче, что он сказал:\n '{transcript}'"
    await update.message.reply_text(cust_message)

# Handler for the /transcribe command
async def transcribe_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Ensure the command is in reply to a voice message
    if not update.message.reply_to_message or not update.message.reply_to_message.voice:
        await update.message.reply_text("Please use /huh in reply to a voice message.")
        return
    
    # Transcribe the replied-to voice message
    await transcribe_voice(update, context, message=update.message.reply_to_message.voice)