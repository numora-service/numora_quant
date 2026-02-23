from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
from telegram.request import HTTPXRequest
from order import MARKET

from hyperliquid.utils import constants
from app.data.hype_api._hype_utils import setup, klines
import json

address, info, exchange = setup(base_url=constants.MAINNET_API_URL, skip_ws=True)

# Ganti dengan Token dari BotFather
TOKEN = '8448081676:AAFk5xLgxdDrux9J-icOswVC8Qb6Pb4ZSNQ'

# Perintah /start 
async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text('Bot Algoritma Trading Aktif. Gunakan /long untuk menu.')
    
async def short_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    MARKET("SHORT", "HYPE", 1, 10)
    
    await update.message.reply_text('Menjalankan Short')

async def long_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    Res = MARKET("LONG", "HYPE", 1, 10)
    
    await update.message.reply_text('Menjalankan Long ')
    
async def close_all_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    close = exchange.market_close("HYPE")
    await update.message.reply_text('Menutup semua posisi')
    
async def position_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_state = info.user_state(address)
    SendMsg = json.dumps(user_state, indent =2)
    await update.message.reply_text(SendMsg)


# Perintah /help
async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text('Saya bisa membantu memantau Volume Profile atau mengirim alert harga.')

# Respon untuk pesan teks biasa
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text: str = update.message.text.lower()
    
    # Contoh logika sederhana
    if 'status' in text:
        await update.message.reply_text('Semua sistem algoritma berjalan normal.')
    else:
        await update.message.reply_text(f'Anda mengirim: {text}')

# Error handler
async def error(update: Update, context: ContextTypes.DEFAULT_TYPE):
    print(f'Update {update} menyebabkan error: {context.error}')

if __name__ == '__main__':
    print('Bot sedang berjalan...')
    
    # Konfigurasi request yang lebih tangguh
    req = HTTPXRequest(
        connect_timeout=30,  # Menunggu koneksi dibuka
        read_timeout=30,     # Menunggu data masuk
        write_timeout=30,    # Menunggu data terkirim (PENTING untuk kirim balas)
        pool_timeout=30
    )

    app = (
        Application.builder()
        .token(TOKEN)
        .request(req)
        .build()
    )

    # Tambahkan handler seperti sebelumnya...
    app.add_handler(CommandHandler('start', start_command))
    # app.add_handler(MessageHandler(filters.TEXT, handle_message))
    
    app.add_handler(CommandHandler('short', short_command))
    app.add_handler(CommandHandler('long',  long_command))
    app.add_handler(CommandHandler('short', close_all_command))
    app.add_handler(CommandHandler('help',  help_command))
    app.add_handler(CommandHandler('position',  position_command))
    
    print('Bot Hyper siap digunakan...')
    # Gunakan polling dengan timeout yang lebih lama
    app.run_polling(poll_interval=3, timeout=30)
   