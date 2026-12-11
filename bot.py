import discord
from discord.ext import commands
import os
import asyncio
from dotenv import load_dotenv
from flask import Flask
import threading

# טעינת משתני סביבה
load_dotenv()
TOKEN = os.getenv('DISCORD_TOKEN')

# --- שרת האינטרנט הקטן שמונע מ-Render להרדים את הבוט ---
app = Flask(__name__)

@app.route('/')
def health_check():
    return "Bot is alive and running!", 200

def run_web_server():
    # Render מגדיר את הפורט אוטומטית, אם לא - נשתמש ב-8080
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)

# --- הגדרת הבוט ---
intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix='!', intents=intents)

@bot.event
async def on_ready():
    print(f'[KX] הבוט מחובר בתור {bot.user}')
    print('מוכן לעבודה.')

@bot.command()
async def ping(ctx):
    await ctx.send('Pong! הבוט עובד.')

@bot.command()
async def user(ctx, username: str):
    await ctx.send(f'מתחיל סריקה עבור השם: **{username}**... זה יכול לקחת דקה.')
    try:
        process = await asyncio.create_subprocess_exec(
            "python", "-m", "maigret", username, "--no-color", "--timeout", "15",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        stdout, stderr = await process.communicate()
        output = stdout.decode('utf-8', errors='ignore')
        
        found_links = []
        for line in output.split('\n'):
            if line.startswith('[+]'):
                found_links.append(line.replace('[+]', '•'))
        
        if not found_links:
            await ctx.send(f'לא נמצאו תוצאות עבור **{username}**.')
        else:
            result_text = '\n'.join(found_links)
            if len(result_text) > 1900:
                result_text = result_text[:1900] + "\n...(הפלט ארוך מדי, הוצג רק חלק)"
                
            embed = discord.Embed(title=f"תוצאות OSINT עבור {username}", description=result_text, color=discord.Color.blue())
            await ctx.send(embed=embed)
            
    except Exception as e:
        await ctx.send(f'שגיאה בסריקה: {str(e)}')

# --- הפעלה ---
if __name__ == "__main__":
    # 1. מפעיל את שרת הווב ברקע (בשביל Render)
    threading.Thread(target=run_web_server, daemon=True).start()
    print("Web server started for Render health check.")
    
    # 2. מפעיל את הבוט של דיסקורד
    bot.run(TOKEN)
