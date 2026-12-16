"""Customer-facing inventory problems. Never echo upstream exception text."""
import re

QUANTITY = "Please enter a whole number of at least 1. How many units do you need?"
READ_ONLY = "I can check stock and plan collections, but I can't add, remove or change branch stock."
RESERVATION = "I can't reserve products. I can check availability and suggest where to collect them."
SHIPMENT = "I don't have shipment or restocking dates. I can check current branch stock."
SKU = re.compile(r"\bHB-[A-Z0-9]+(?:-[A-Z0-9]+)*\b", re.I)


def invalid_input(message):
    return {"status": "clarification", "reason": "invalid_input", "message": message}


def unsupported(message):
    return {"status": "unavailable", "reason": "unsupported", "message": message}


def service_error(message):
    return {"status": "unavailable", "reason": "service_error", "message": message}


def request_problem(question):
    """Catch explicit unsupported actions and invalid counts before model conversion."""
    text = question.strip().casefold().replace("−", "-")
    if re.search(r"\b(reserve|reservations?|put .+ on hold|hold .+ for me|set aside)\b", text):
        return unsupported(RESERVATION)
    if re.search(r"\b(shipments?|restock(?:ing|ed)?|back in stock|next delivery)\b", text):
        return unsupported(SHIPMENT)
    change = re.search(r"\b(add|remove|delete|increase|decrease|update|adjust|transfer|set)\b", text)
    if (change and re.search(r"\b(stock|inventory|branch|to|from|at|in)\b", text[change.end():])
            and not re.search(r"\b(add up|together|combined|total|my (order|request|basket)|collection plan)\b", text)):
        return unsupported(READ_ONLY)

    # Exclude SKU segments, prices and product specifications such as 2.5 inch drives.
    for match in re.finditer(r"(?<![\w.$-])-?\d+(?:\.\d+)?\b", text):
        number = match.group()
        if not (number.startswith("-") or "." in number or not number.strip("0")):
            continue
        before, after = text[:match.start()].strip(), text[match.end():].strip()
        if re.match(r'-?\s*(inch(?:es)?|in|cm|mm|kg|gb|tb|mb|ghz|hz|w|usd|aud|dollars?|port)\b|["″%]', after):
            continue
        if re.search(r"\b(price|under|over|below|above|costs?|id|sku|usb|version|model)$", before):
            continue
        count_context = re.search(
            r"\b(need|want|buy|order|collect|get|purchase|for|of|and|to|quantity|qty|take|supply|find|pick up)\s*[:=]?$",
            before,
        )
        if not before or count_context or re.match(r"(units?|items?|monitors?|keyboards?|laptops?)\b|hb-", after):
            return invalid_input(QUANTITY)
    return None


def lookup_problem(tool, code, args):
    """Map a tool and error code to an actionable response."""
    if code == "invalid_identifier":
        return invalid_input("Please check the product ID or SKU. You can enter a number, a SKU like HB-KBD-4101, or a product name.")
    if code == "not_found" and tool == "get_product":
        value = str(args.get("product_id_or_sku", "")).strip()
        label = value if re.fullmatch(r"[a-zA-Z0-9-]{1,60}", value) else "that product"
        return invalid_input(f"I couldn't find {label} in the catalogue. Could you check the SKU or give me the product name?")
    if code == "not_found" and tool == "get_stock_by_branch":
        return invalid_input("I couldn't find that branch. Which branch would you like to check?")
    if code == "invalid_order":
        return invalid_input("Please provide at least one product and a whole number of units for each.")
    if code == "invalid_quantity":
        return invalid_input(QUANTITY)
    subject = "Product information" if tool in ("list_products", "get_product") else "Branch stock information"
    if code == "timeout":
        return service_error("The inventory lookup timed out. Please try again.")
    if code == "api_error":
        return service_error("The product service returned an error. Please try again later.")
    if code == "invalid_response":
        return service_error(f"{subject} couldn't be verified. Please try again.")
    return service_error(f"{subject} is temporarily unavailable. Please try again.")
