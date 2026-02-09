import os
import time
import logging
import json
import asyncio
from telegram import Bot
from telegram.error import TelegramError
import yt_dlp

# --- Configuration ---
TOKEN = os.getenv("TELEGRAM_TOKEN")
# Your personal User ID (get this from @userinfobot)
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
CHANNEL_URL = os.getenv("YOUTUBE_CHANNEL_URL", "https://www.youtube.com/@AI4Next")
CHECK_INTERVAL = 600  # Check every 10 minutes

# Setup Logging
logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)
logger = logging.getLogger(__name__)

# State file to store the last processed video ID
STATE_FILE = "last_video.txt"

def get_latest_video_id(channel_url):
    """Fetches the ID of the newest video on the channel without downloading it."""
    ydl_opts = {
        'quiet': True,
        'extract_flat': True,
        'playlist_end': 1,  # Only look at the most recent video
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        try:
            info = ydl.extract_info(channel_url, download=False)
            if 'entries' in info and info['entries']:
                return info['entries'][0]['id']
        except Exception as e:
            logger.error(f"Error fetching channel info: {e}")
    return None

def download_video(video_id):
    """Downloads the video. Returns filename if successful, None if failed."""
    video_url = f"https://www.youtube.com/watch?v={video_id}"
    
    # Try to download a format that fits under 50MB, otherwise best mp4
    # Note: Precise size prediction is hard, so we aim for best compatibility
    ydl_opts = {
        'format': 'best[ext=mp4]',
        'outtmpl': '%(id)s.%(ext)s',
        'quiet': True,
        'max_filesize': 50 * 1024 * 1024,  # 50MB limit trigger (stops download if too big)
    }
    
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([video_url])
            return f"{video_id}.mp4"
    except yt_dlp.utils.DownloadError:
        logger.warning(f"Video {video_id} might be too large or unavailable.")
        return None
    except Exception as e:
        logger.error(f"Download error: {e}")
        return None

async def send_to_telegram(video_id, file_path):
    """Sends video file or link to Telegram."""
    bot = Bot(token=TOKEN)
    video_url = f"https://www.youtube.com/watch?v={video_id}"

    try:
        if file_path and os.path.exists(file_path):
            file_size = os.path.getsize(file_path)
            # Double check 50MB limit (Telegram API limit is ~50MB)
            if file_size < 49 * 1024 * 1024: 
                logger.info(f"Sending video file: {file_path}")
                await bot.send_video(chat_id=CHAT_ID, video=open(file_path, 'rb'), caption=f"New Video!\n{video_url}")
            else:
                logger.info("File too large for Telegram API. Sending link.")
                await bot.send_message(chat_id=CHAT_ID, text=f"New Video (Too large to upload):\n{video_url}")
        else:
            logger.info("No file downloaded (likely too large). Sending link.")
            await bot.send_message(chat_id=CHAT_ID, text=f"New Video found:\n{video_url}")
    except TelegramError as e:
        logger.error(f"Telegram error: {e}")
    finally:
        # Cleanup: Delete the file after sending
        if file_path and os.path.exists(file_path):
            os.remove(file_path)

def main():
    logger.info("Bot started...")
    
    # Load last seen video
    last_seen_id = None
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r") as f:
            last_seen_id = f.read().strip()
    
    # Main Loop
    while True:
        try:
            logger.info("Checking for new videos...")
            latest_id = get_latest_video_id(CHANNEL_URL)
            
            if latest_id and latest_id != last_seen_id:
                logger.info(f"New video found: {latest_id}")
                
                # Download
                file_path = download_video(latest_id)
                
                # Send (Run async function in sync loop)
                asyncio.run(send_to_telegram(latest_id, file_path))
                
                # Update state
                last_seen_id = latest_id
                with open(STATE_FILE, "w") as f:
                    f.write(last_seen_id)
            else:
                logger.info("No new videos.")
                
        except Exception as e:
            logger.error(f"Unexpected error in main loop: {e}")
            
        time.sleep(CHECK_INTERVAL)

if __name__ == "__main__":
    main()
