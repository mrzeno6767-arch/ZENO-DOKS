import discord
from discord.ext import commands
import os
import asyncio
from dotenv import load_dotenv
from flask import Flask
import threading
import aiohttp
from bs4 import BeautifulSoup
import urllib.parse
import re

load_dotenv()
TOKEN = os.getenv('DISCORD_TOKEN')
TRUECALLER_ID = os.getenv('TRUECALLER_INSTALLATION_ID') # אופציונלי

app = Flask(__name__)

@app.route('/')
def health_check():
    return "Bot is alive and running!", 200

def run_web_server():
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix='!', intents=intents)

@bot.event
async def on_ready():
    print(f'[KX] הבוט מחובר בתור {bot.user}')

@bot.command()
async def ping(ctx):
    await ctx.send('Pong! הבוט עובד.')

# ------------------ חיפוש לפי שם משתמש (Maigret) ------------------
@bot.command()
async def user(ctx, username: str):
    clean_username = username.replace('@', '').strip()
    await ctx.send(f'מתחיל סריקה עבור השם: **{clean_username}**...')
    try:
        process = await asyncio.create_subprocess_exec(
            "python", "-m", "maigret", clean_username, "--no-color", "--timeout", "15",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        stdout, stderr = await process.communicate()
        output = stdout.decode('utf-8', errors='ignore')
        
        found_links = []
        for line in output.split('\n'):
            if line.startswith('[+]') and 'http' in line:
                # ניקוי הפלט כדי שיהיה קריא
                clean_line = line.replace('[+]', '•').strip()
                found_links.append(clean_line)
        
        if not found_links:
            await ctx.send(f'לא נמצאו תוצאות עבור **{clean_username}**.')
        else:
            result_text = '\n'.join(found_links)
            if len(result_text) > 1900:
                result_text = result_text[:1900] + "\n...(הפלט ארוך מדי)"
            embed = discord.Embed(title=f"תוצאות OSINT עבור {clean_username}", description=result_text, color=discord.Color.blue())
            await ctx.send(embed=embed)
    except Exception as e:
        await ctx.send(f'שגיאה בסריקה: {str(e)}')

# ------------------ חיפוש משולב (טלפון / שם) ------------------
@bot.command()
async def check(ctx, *, query: str):
    await ctx.send(f"מחפש מידע על: **{query}**... אנא המתן.")
    
    # זיהוי אם הקלט הוא מספר טלפון
    is_phone = bool(re.fullmatch(r'[\d\-\+\(\) ]{9,15}', query))
    found_info = []

    try:
        async with aiohttp.ClientSession() as session:
            if is_phone:
                # --- חיפוש טלפון ב-B144 ---
                url = f"https://www.b144.co.il/search?q={urllib.parse.quote(query)}"
                headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}
                async with session.get(url, headers=headers, timeout=10) as resp:
                    if resp.status == 200:
                        html = await resp.text()
                        soup = BeautifulSoup(html, 'html.parser')
                        # חילוץ שם וכתובת (מבנה האתר משתנה, זהו ניסיון כללי)
                        name_tag = soup.find('h2', class_='result-title')
                        address_tag = soup.find('div', class_='result-address')
                        if name_tag:
                            found_info.append(f"👤 **שם:** {name_tag.text.strip()}")
                        if address_tag:
                            found_info.append(f"📍 **כתובת:** {address_tag.text.strip()}")

                # --- חיפוש טלפון ב-Truecaller (אם הוגדר ID) ---
                if TRUECALLER_ID:
                    try:
                        import truecallerpy
                        # שימוש בפונקציה האסינכרונית
                        tc_result = await asyncio.to_thread(
                            truecallerpy.search_phonenumber,
                            phoneNumber=query,
                            countryCode="IL",
                            installationId=TRUECALLER_ID
                        )
                        if tc_result and 'data' in tc_result:
                            name = tc_result['data'][0].get('name')
                            if name:
                                found_info.append(f"📱 **שם (Truecaller):** {name}")
                    except Exception as e:
                        print(f"Truecaller error: {e}")

            else:
                # --- חיפוש שם ב-data.gov.il (API רשמי) ---
                # שימוש ב-API של data.gov.il לחיפוש כללי
                api_url = f"https://data.gov.il/api/3/action/datastore_search?q={urllib.parse.quote(query)}&limit=5"
                async with session.get(api_url, timeout=10) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        records = data.get('result', {}).get('records', [])
                        for rec in records:
                            # שולף רק שדות רלוונטיים
                            for key, val in rec.items():
                                if key.lower() in ['שם', 'שם_פרטי', 'שם_משפחה', 'name', 'phone', 'טלפון', 'כתובת', 'address'] and val:
                                    found_info.append(f"🔹 **{key}:** {val}")

                # --- חיפוש שם משתמש ב-Maigret (כדי למצוא טיקטוק/אינסטגרם) ---
                # אם השם הוא בעצם שם משתמש, נריץ גם את maigret
                process = await asyncio.create_subprocess_exec(
                    "python", "-m", "maigret", query, "--no-color", "--timeout", "10",
                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
                )
                stdout, _ = await process.communicate()
                output = stdout.decode('utf-8', errors='ignore')
                for line in output.split('\n'):
                    if line.startswith('[+]') and ('tiktok.com' in line or 'instagram.com' in line):
                        found_info.append(f"📱 **פרופיל חברתי:** {line.replace('[+]', '').strip()}")

        # --- בניית התגובה ---
        if found_info:
            clean_info = list(dict.fromkeys(found_info)) # הסרת כפילויות תוך שמירה על סדר
            embed = discord.Embed(
                title="🔍 מצאתי פרטים",
                description="\n".join(clean_info[:15]),
                color=discord.Color.green()
            )
            embed.set_footer(text="המידע נאסף ממקורות פתוחים.")
            await ctx.send(embed=embed)
        else:
            await ctx.send("❌ לא מצאתי פרטים על השאילתה הזו במאגרים הפתוחים.")
            
    except Exception as e:
        await ctx.send("❌ חלה שגיאה בחיפוש. ייתכן שהמאגר חסום כרגע.")
        print(f"Error in check command: {e}")

# ------------------ הפעלה ------------------
if __name__ == "__main__":
    threading.Thread(target=run_web_server, daemon=True).start()
    print("Web server started.")
    bot.run(TOKEN)
