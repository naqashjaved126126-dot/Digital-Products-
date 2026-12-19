import json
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
VAULT_CHAT_ID = int(os.environ.get("VAULT_CHAT_ID", "-1006002650996"))  # Digital Products Vault[span_1](start_span)[span_1](end_span)
PAYMENT_INFO = os.environ.get(
    "PAYMENT_INFO",
    "EasyPaisa: 03112200188 (Naqash Javed)\nSadaPay: 03165415043 (Muhammad Absham)",
)
DEBUG_VAULT = os.environ.get("DEBUG_VAULT", "1") == "1"
PRODUCTS_FILE = "products.json"

DEFAULT_PRODUCTS = {
    "pack1": {
        "title": "Daak Suit",
        "price_pkr": 0,
        "file_id": "BQACAgQAAyEFAAMBZckvdAADBGsms-HYyGRGB5sFhB3E0tnb97ISAAIOIgAC0lA5UejjjVl0tKFFPQQ",
        "protect": False,
    },
    "pack2": {
        "title": "Creator Checklist & Templates",
        "price_pkr": 300,
        "file_id": "REPLACE_WITH_FILE_ID",
        "protect": False,
    },
}

def load_products() -> dict:
    if os.path.exists(PRODUCTS_FILE):
        try:
            with open(PRODUCTS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict) and data:
                    return data
        except Exception:
            pass
    return dict(DEFAULT_PRODUCTS)

def save_products(products: dict) -> None:
    try:
        with open(PRODUCTS_FILE, "w", encoding="utf-8") as f:
            json.dump(products, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

PRODUCTS = load_products()
PENDING_ORDERS = {}          # buyer_id -> prod_key
PENDING_NEW_FILES = {}       # token -> {"title": ..., "file_id": ...}
AWAITING_CUSTOM_PRICE = {}   # admin_id -> token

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

def format_price(product: dict) -> str:
    return "Free" if product.get("price_pkr", 0) == 0 else f"PKR {product['price_pkr']}"

def extract_file_info(msg):
    if msg.document:
        return msg.document.file_id, (msg.caption or msg.document.file_name or "Digital File")
    if msg.video:
        return msg.video.file_id, (msg.caption or "Video Pack")
    if msg.audio:
        return msg.audio.file_id, (msg.caption or msg.audio.file_name or "Audio Pack")
    if msg.photo:
        return msg.photo[-1].file_id, (msg.caption or "Image Pack")
    return None, None

async def on_vault_post(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    if not msg:
        return

    if DEBUG_VAULT:
        try:
            await context.bot.send_message(
                ADMIN_ID,
                f"DEBUG chat_id={msg.chat_id} type={msg.chat.type} vault_env={VAULT_CHAT_ID}"
            )
        except Exception:
            pass

    if VAULT_CHAT_ID != 0 and msg.chat_id != VAULT_CHAT_ID:
        return

    file_id, title = extract_file_info(msg)
    if not file_id:
        return

    token = f"f{msg.message_id}"
    PENDING_NEW_FILES[token] = {"title": title[:80], "file_id": file_id}

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("Free", callback_data=f"setprice:{token}:0"),
            InlineKeyboardButton("PKR 200", callback_data=f"setprice:{token}:200"),
            InlineKeyboardButton("PKR 300", callback_data=f"setprice:{token}:300"),
        ],
        [
            InlineKeyboardButton("PKR 500", callback_data=f"setprice:{token}:500"),
            InlineKeyboardButton("Custom Price", callback_data=f"setprice:{token}:custom"),
        ],
    ])
    await context.bot.send_message(
        chat_id=ADMIN_ID,
        text=(
            f"Nayi file vault mein mili:\n"
            f"Title: {title[:80]}\n"
            f"file_id: {file_id}\n\n"
            f"Is product ki price choose karein:"
        ),
        reply_markup=keyboard,
    )

async def on_set_price(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if q.from_user.id != ADMIN_ID:
        await q.answer("Unauthorized", show_alert=True)
        return
    await q.answer()

    _, token, price_part = q.data.split(":", 2)
    item = PENDING_NEW_FILES.get(token)
    if not item:
        await q.edit_message_text("Yeh item expire ho chuka hai. File dobara upload karein.")
        return

    if price_part == "custom":
        AWAITING_CUSTOM_PRICE[ADMIN_ID] = token
        await q.edit_message_text(
            f"Title: {item['title']}\n"
            "Ab PKR mein price likh kar bhejein (sirf number, e.g. 750):"
        )
        return

    price_pkr = int(price_part)
    prod_key = f"prod_{token}"
    PRODUCTS[prod_key] = {
        "title": item["title"],
        "price_pkr": price_pkr,
        "file_id": item["file_id"],
        "protect": price_pkr > 0,
    }
    save_products(PRODUCTS)
    PENDING_NEW_FILES.pop(token, None)
    await q.edit_message_text(
        f"Save ho gaya!\n{item['title']} — {format_price(PRODUCTS[prod_key])}\nAb /shop mein live hai."
    )

async def on_admin_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if user_id != ADMIN_ID or user_id not in AWAITING_CUSTOM_PRICE:
        return

    raw = (update.message.text or "").strip()
    if not raw.isdigit():
        await update.message.reply_text("Sirf numbers likhein (e.g. 0 ya 750).")
        return

    token = AWAITING_CUSTOM_PRICE.pop(user_id)
    item = PENDING_NEW_FILES.pop(token, None)
    if not item:
        await update.message.reply_text("Item nahi mila. File dobara upload karein.")
        return

    price_pkr = int(raw)
    prod_key = f"prod_{token}"
    PRODUCTS[prod_key] = {
        "title": item["title"],
        "price_pkr": price_pkr,
        "file_id": item["file_id"],
        "protect": price_pkr > 0,
    }
    save_products(PRODUCTS)
    await update.message.reply_text(
        f"Save ho gaya!\n{item['title']} — {format_price(PRODUCTS[prod_key])}\nAb /shop mein live hai."
    )

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Assalam-o-Alaikum! Digital products dekhne ke liye /shop likhein."
    )

async def shop(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [InlineKeyboardButton(f"{v['title']} - {format_price(v)}", callback_data=f"buy:{k}")]
        for k, v in PRODUCTS.items()
    ]
    await update.message.reply_text(
        "Available Products:", reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def on_buy(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    prod_key = q.data.split(":", 1)[1]
    product = PRODUCTS.get(prod_key)
    if not product:
        await q.message.reply_text("Product available nahi hai.")
        return

    buyer_id = q.from_user.id
    if product.get("price_pkr", 0) == 0:
        file_id = product["file_id"]
        if not file_id or file_id == "REPLACE_WITH_FILE_ID":
            await q.message.reply_text("Yeh free item abhi upload hona baqi hai. Thori dair baad try karein.")
            return
        await context.bot.send_document(
            chat_id=buyer_id,
            document=file_id,
            caption=f"Free delivery: {product['title']}",
            protect_content=product.get("protect", False),
        )
        return

    PENDING_ORDERS[buyer_id] = prod_key
    await q.message.reply_text(
        f"Selected: {product['title']} ({format_price(product)})\n\n"
        f"Payment Accounts:\n{PAYMENT_INFO}\n\n"
        "Payment bhej kar screenshot yahan upload karein."
    )

async def on_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if user_id not in PENDING_ORDERS:
        return
    prod_key = PENDING_ORDERS[user_id]
    product = PRODUCTS.get(prod_key, {})
    photo_id = update.message.photo[-1].file_id

    keyboard = [[
        InlineKeyboardButton("Approve", callback_data=f"approve:{user_id}:{prod_key}"),
        InlineKeyboardButton("Reject", callback_data=f"reject:{user_id}"),
    ]]
    await context.bot.send_photo(
        chat_id=ADMIN_ID,
        photo=photo_id,
        caption=(
            f"Order from {user_id}\n"
            f"Product: {product.get('title', prod_key)} ({format_price(product)})"
        ),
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
        product = PRODUCTS.get(prod_key)
        if not product or not product.get("file_id") or product["file_id"] == "REPLACE_WITH_FILE_ID":
            await q.edit_message_caption(caption=f"FAILED: Missing file_id for {prod_key}")
            return
        await context.bot.send_document(
            chat_id=buyer_id,
            document=product["file_id"],
            caption=f"Payment confirmed! Here is: {product['title']}",
            protect_content=product.get("protect", False),
        )
        PENDING_ORDERS.pop(buyer_id, None)
        await q.edit_message_caption(caption=f"APPROVED for {buyer_id} ({product['title']})")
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
    app.add_handler(CallbackQueryHandler(on_set_price, pattern=r"^setprice:"))
    app.add_handler(CallbackQueryHandler(on_buy, pattern=r"^buy:"))
    app.add_handler(CallbackQueryHandler(on_admin_decision, pattern=r"^(approve|reject):"))
    app.add_handler(MessageHandler(filters.ChatType.CHANNEL, on_vault_post))
    app.add_handler(MessageHandler(filters.PHOTO, on_photo))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND & filters.User(ADMIN_ID), on_admin_text))

    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
