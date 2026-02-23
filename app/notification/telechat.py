# import asyncio
# from telegram import Bot

# async def main():
#     bot = Bot(token='8448081676:AAFk5xLgxdDrux9J-icOswVC8Qb6Pb4ZSNQ')
#     chat_id = "762808655" # Chat ID kamu dari log tadi
    
#     print("Mencoba mengirim notifikasi...")
#     try:
#         await bot.send_message(
#             chat_id=chat_id, 
#             text="⚠️ ALERT: Harga mendekati POC (Point of Control)!"
#         )
#         print("Notifikasi terkirim!")
#     except Exception as e:
#         print(f"Gagal mengirim: {e}")

# if __name__ == '__main__':
#     asyncio.run(main())

import requests

def kirim_alert_trading(pesan):
    token = '8448081676:AAFk5xLgxdDrux9J-icOswVC8Qb6Pb4ZSNQ'
    chat_id = '762808655'
    url = f"https://api.telegram.org/bot{token}/sendMessage?chat_id={chat_id}&text={pesan}"
    
    try:
        requests.get(url, timeout=10)
        print("Alert terkirim ke Telegram!")
    except Exception as e:
        print(f"Gagal kirim alert: {e}")
        
        