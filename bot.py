import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder, CommandHandler, CallbackQueryHandler,
    MessageHandler, ContextTypes, filters
)

BOT_TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])

PRODUCTS = {
    "pack1": {
        "title": "Urdu Poetry BG Pack (HD)",
        "price": "PKR 500",
        "file_id": "REPLACE_WITH_FILE_ID",
        "protect": True,
    },
    "pack2": {
        "title": "Creator Checklist & Templates",
        "price": "PKR 300",
        "file_id:
BQACAgQAAyEFAAMBZckvdAADBGsms-HYyGRGB5sFhB3E0tnb97ISAAIOIgAC0lA5UejjjVl0tKFFPQQ",
        "protect": False,
    },
}

PENDING_ORDERS = {}

class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK")
    def log_message(self, format, *args):
        return

def start_health_server():
    port = int(os.environ.get("PORT", "10000"))
    server = HTTPServer(("0.0.0.0", port), HealthHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Assalam-o-Alaikum! Digital products dekhne ke liye /shop likhein."
    )

async def shop(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [InlineKeyboardButton(f"{v['title']} - {v['price']}", callback_data=f"buy:{k}")]
        for k, v in PRODUCTS.items()
    ]
    await update.message.reply_text(
        "Available Products:", reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def on_buy(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    prod_key = q.data.split(":")[1]
    product = PRODUCTS[prod_key]
    PENDING_ORDERS[q.from_user.id] = prod_key
    await q.message.reply_text(
        f"Selected: {product['title']} ({product['price']})\n"
        "Payment bhej kar screenshot yahan upload karein."
    )

async def on_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if user_id not in PENDING_ORDERS:
        return
    prod_key = PENDING_ORDERS[user_id]
    photo_id = update.message.photo[-1].file_id

    keyboard = [[
        InlineKeyboardButton("Approve", callback_data=f"approve:{user_id}:{prod_key}"),
        InlineKeyboardButton("Reject", callback_data=f"reject:{user_id}"),
    ]]
    await context.bot.send_photo(
        chat_id=ADMIN_ID,
        photo=photo_id,
        caption=f"Order from {user_id} | Product: {prod_key}",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )
    await update.message.reply_text("Screenshot admin ko bhej diya gaya hai. Approval ka wait karein.")

async def on_admin_decision(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if q.from_user.id != ADMIN_ID:
        await q.answer("Unauthorized", show_alert=True)
        return
    await q.answer()
    parts = q.data.split(":")
    action = parts[0]
    buyer_id = int(parts[1])

    if action == "approve":
        prod_key = parts[2]
        product = PRODUCTS[prod_key]
        await context.bot.send_document(
            chat_id=buyer_id,
            document=product["file_id"],
            caption=f"Payment confirmed! Here is: {product['title']}",
            protect_content=product["protect"],
        )
        PENDING_ORDERS.pop(buyer_id, None)
        await q.edit_message_caption(caption=f"APPROVED for {buyer_id} ({prod_key})")
    else:
        PENDING_ORDERS.pop(buyer_id, None)
        await q.edit_message_caption(caption=f"REJECTED for {buyer_id}")

async def get_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID or not update.message.reply_to_message:
        return
    msg = update.message.reply_to_message
    fid = (msg.document.file_id if msg.document else
           msg.video.file_id if msg.video else
           msg.photo[-1].file_id if msg.photo else None)
    await update.message.reply_text(f"file_id:\n{fid}")

def main():
    start_health_server()
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("shop", shop))
    app.add_handler(CommandHandler("getid", get_id))
    app.add_handler(CallbackQueryHandler(on_buy, pattern=r"^buy:"))
    app.add_handler(CallbackQueryHandler(on_admin_decision, pattern=r"^(approve|reject):"))
    app.add_handler(MessageHandler(filters.PHOTO, on_photo))
    app.run_polling()

if __name__ == "__main__":
    main()
