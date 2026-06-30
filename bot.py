import os
import sys
import logging
import io
from PIL import Image
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, filters, CallbackQueryHandler, ContextTypes

# --- Setup Logging ---
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# --- Environment Variable Handling ---
def get_token():
    token = os.environ.get('BOT_TOKEN') or os.environ.get('TELEGRAM_BOT_TOKEN')
    if not token:
        logger.error("❌ No BOT_TOKEN found! Please add it to Railway Variables.")
        sys.exit(1)
    return token

TOKEN = get_token()
logger.info("✅ Bot token loaded successfully!")

# --- Bot Constants ---
# The bot will support converting between these popular formats [citation:5][citation:6]
SUPPORTED_FORMATS = {
    'JPEG': '📷 JPEG (JPG)',
    'PNG': '🖼️ PNG',
    'WEBP': '🌐 WebP',
    'GIF': '🎬 GIF',
    'BMP': '🖨️ BMP',
}

# Store user's state: user_id -> {'input_format': str, 'output_format': str}
user_state = {}

# --- Helper Functions ---
def build_format_keyboard(action: str) -> InlineKeyboardMarkup:
    """Builds an inline keyboard for selecting an image format."""
    keyboard = []
    row = []
    for fmt_key, fmt_name in SUPPORTED_FORMATS.items():
        row.append(InlineKeyboardButton(fmt_name, callback_data=f"{action}_{fmt_key}"))
        if len(row) == 2:
            keyboard.append(row)
            row = []
    if row:
        keyboard.append(row)
    keyboard.append([InlineKeyboardButton("❌ Cancel", callback_data=f"{action}_cancel")])
    return InlineKeyboardMarkup(keyboard)

# --- Command Handlers ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Send a welcome message and instructions."""
    await update.message.reply_text(
        f"🖼️ **Welcome to ImagConverterbot!**\n\n"
        "I can convert images between popular formats like JPG, PNG, and WEBP.\n\n"
        "**How to use:**\n"
        "1. Send me an image.\n"
        "2. I'll ask you for the output format.\n"
        "3. I'll convert it and send it back!\n\n"
        "Send an image now to get started."
    )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Send a help message."""
    await update.message.reply_text(
        "📖 **How to use ImagConverterbot:**\n\n"
        "1. Send me any image file.\n"
        "2. Choose the format you want to convert to from the buttons.\n"
        "3. I'll send you back the converted image.\n\n"
        "**Supported Formats:**\n"
        "• JPEG (JPG)\n"
        "• PNG\n"
        "• WebP\n"
        "• GIF\n"
        "• BMP"
    )

# --- Core Conversion Logic ---
async def convert_image(image_data: bytes, output_format: str) -> bytes:
    """Converts image data to the specified format using Pillow."""
    try:
        # Open image from binary data
        img = Image.open(io.BytesIO(image_data))
        
        # Handle format-specific quirks, e.g., JPEG doesn't support transparency [citation:5]
        if output_format.upper() == 'JPEG' and img.mode == 'RGBA':
            background = Image.new('RGB', img.size, (255, 255, 255))
            background.paste(img, mask=img.split()[3])  # Use alpha channel as mask
            img = background
        
        # Save image to a buffer in the desired format
        output_buffer = io.BytesIO()
        img.save(output_buffer, format=output_format.upper())
        return output_buffer.getvalue()
    except Exception as e:
        logger.error(f"Conversion error: {e}")
        raise e

# --- Callback Handler for Buttons ---
async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handles the logic after a user clicks a button."""
    query = update.callback_query
    await query.answer()
    
    user_id = update.effective_user.id
    data = query.data

    # Handle output format selection
    if data.startswith("conv_"):
        if data == "conv_cancel":
            await query.edit_message_text("❌ Conversion cancelled. You can send a new image to try again.")
            user_state.pop(user_id, None)
            return
        
        output_format = data.replace("conv_", "")
        state = user_state.get(user_id)
        
        if not state or not state.get('image_data'):
            await query.edit_message_text("❌ Please send an image first!")
            return

        # Convert the image
        try:
            converted_data = await convert_image(state['image_data'], output_format)
            
            # Determine file extension
            ext = output_format.lower()
            if ext == 'jpeg':
                ext = 'jpg'
            
            # Send the converted image back to the user
            await update.effective_chat.send_document(
                document=io.BytesIO(converted_data),
                filename=f"converted.{ext}",
                caption=f"✅ **Conversion complete!**\nOutput format: {SUPPORTED_FORMATS[output_format]}"
            )
            await query.edit_message_text("🎉 Done! To convert another image, just send it.")
            user_state.pop(user_id, None)  # Clear state after successful conversion

        except Exception as e:
            logger.error(f"Conversion failed for user {user_id}: {e}")
            await query.edit_message_text(f"❌ Sorry, I couldn't convert this image. Error: {e}")

# --- Message Handlers ---
async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handles when a user sends a photo."""
    user_id = update.effective_user.id
    photo_file = await update.message.photo[-1].get_file()
    image_data = await photo_file.download_as_bytearray()
    
    user_state[user_id] = {'image_data': image_data}
    
    keyboard = build_format_keyboard("conv")
    await update.message.reply_text(
        "🖼️ **Great! Now, select the output format:**",
        reply_markup=keyboard
    )

async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handles when a user sends a document (file)."""
    document = update.message.document
    if document.mime_type and document.mime_type.startswith('image/'):
        user_id = update.effective_user.id
        file = await document.get_file()
        image_data = await file.download_as_bytearray()
        
        user_state[user_id] = {'image_data': image_data}
        
        keyboard = build_format_keyboard("conv")
        await update.message.reply_text(
            "🖼️ **Great! Now, select the output format:**",
            reply_markup=keyboard
        )
    else:
        await update.message.reply_text("📎 Please send an image file (JPG, PNG, GIF, etc.).")

# --- Main Function ---
def main() -> None:
    """Start the bot."""
    try:
        application = Application.builder().token(TOKEN).build()

        # Add command handlers
        application.add_handler(CommandHandler("start", start))
        application.add_handler(CommandHandler("help", help_command))

        # Add callback handler for inline buttons
        application.add_handler(CallbackQueryHandler(button_callback, pattern="^conv_"))

        # Add message handlers
        application.add_handler(MessageHandler(filters.PHOTO, handle_photo))
        application.add_handler(MessageHandler(filters.Document.IMAGE, handle_document))

        # Start the Bot (using long polling for Railway) [citation:11]
        logger.info("🚀 ImagConverterbot started successfully!")
        application.run_polling()

    except Exception as e:
        logger.error(f"❌ Fatal error: {e}")
        sys.exit(1)

if __name__ == '__main__':
    main()
