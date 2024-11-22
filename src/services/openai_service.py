import requests
import os
from dotenv import load_dotenv
from src.utils.constants import EVIL_MOKA, CHARACTER_DESCRIPTION

# Load environment variables from .env
load_dotenv()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

async def get_gpt_response(conversation_history):
    headers = {
        "Authorization": f"Bearer {OPENAI_API_KEY}",
        "Content-Type": "application/json"
    }
    messages = [{"role": "system", "content": EVIL_MOKA}] + conversation_history

    data = {
        "model": "gpt-4o-mini",
        "messages": messages
    }

    try:
        response = requests.post("https://api.openai.com/v1/chat/completions", headers=headers, json=data)
        response.raise_for_status()
        response_json = response.json()

        if 'choices' in response_json and len(response_json['choices']) > 0:
            return response_json['choices'][0]['message']['content'].strip()
        else:
            print("Unexpected API response:", response_json)
            return "Sorry, I couldn't generate a response. Please try again."

    except requests.exceptions.RequestException as e:
        print(f"API request failed: {e}")
        return "There was a problem connecting to the API. Please try again later."
