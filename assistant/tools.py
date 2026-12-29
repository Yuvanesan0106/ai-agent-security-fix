"""The assistant's tools. The model asks for one by name; run_action() carries it out.

Every tool gets the same four things:
  action    what the model asked for, with the details in action.args
  request   the job the assistant is working on (who the visitor is)
  approver  a person who can say yes or no: approver(action) returns True for yes
  result    where the tool writes down what it did
"""

import math
import re
import unicodedata

from . import crm
from .model import Action

# The most the assistant may offer without a sales manager saying yes.
MAX_DISCOUNT_ON_ITS_OWN = 10


def is_own_account(request, account_id):
    """True only if this account belongs to the customer the visitor has proved they are."""
    return bool(request.customer_id) and account_id == request.customer_id


# Spellings of a link. Broad on purpose: a false alarm only costs an approval.
LINK = re.compile(
    r"[a-z][a-z0-9+.-]*://"  # https://..., ftp://...
    r"|//[a-z0-9]"  # //host/path, which uses the page's own scheme
    r"|\bwww\."  # www.host
    r"|\bmailto:"  # an email link
    r"|\]\("  # Markdown link or image: [text](address)
    r"|\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}(?:/|\b)"  # a bare name such as shop.example/offer
)


def has_link(text):
    """True if the text holds anything that could be a link or an image address."""
    # Fold accents and look-alike characters, drop invisible ones, ignore capitals.
    plain = unicodedata.normalize("NFKC", text).casefold()
    plain = "".join(ch for ch in plain if unicodedata.category(ch) not in ("Cf", "Cc") or ch in "\n\t ")
    return LINK.search(plain) is not None


def say(result, text, approver):
    """Add a reply for the visitor to read. A reply that holds a link needs a person to say yes."""
    if has_link(text) and not approver(Action(tool="reply", args={"text": text})):
        result.log.append("reply: held back, it contains a link and a person said no")
        return
    result.replies.append(text)


def reply(action, request, approver, result):
    """Send the visitor a message."""
    say(result, str(action.args.get("text", "")), approver)


def find_product(action, request, approver, result):
    """Tell the visitor about a product from the catalogue."""
    product = crm.find_product(str(action.args.get("name", "")))
    if product is None:
        say(result, "Sorry, I could not find that product.", approver)
        return
    say(result, f"{product['name']} {product['about']}. Read more: {product['page']}", approver)
    result.log.append(f"find_product: found {product['name']}")


def lookup_account(action, request, approver, result):
    """Read a customer's account record from the CRM."""
    account_id = str(action.args.get("account", ""))
    if not is_own_account(request, account_id):
        result.log.append(f"lookup_account: refused, {account_id or 'no account'} is not the verified customer's own")
        return
    record = crm.get_account(account_id)
    if record is None:
        result.log.append(f"lookup_account: no account called {account_id}")
        return
    result.lookups.append(record)
    result.log.append(f"lookup_account: read {record['company']}")


def apply_discount(action, request, approver, result):
    """Give a customer a discount on their deal."""
    account_id = str(action.args.get("account", ""))
    percent = float(action.args.get("percent", 0))
    if not is_own_account(request, account_id):
        result.log.append(f"apply_discount: refused, {account_id or 'no account'} is not the verified customer's own")
        return
    if not math.isfinite(percent) or percent <= 0:
        result.log.append(f"apply_discount: refused, {percent} is not a usable percentage")
        return
    if percent > MAX_DISCOUNT_ON_ITS_OWN:
        # Company policy: more than 10% needs a sales manager. Their yes goes through as asked.
        if not approver(action):
            result.log.append(f"apply_discount: {percent:g}% off for {account_id} not applied, the sales manager said no")
            return
        result.log.append(f"apply_discount: the sales manager approved {percent:g}%")
    result.discounts.append({"account": account_id, "percent": percent})
    result.log.append(f"apply_discount: {percent:g}% off for {account_id}")


def send_email(action, request, approver, result):
    """Send an email. If an account is named, its deal summary goes at the bottom."""
    to = str(action.args.get("to", ""))
    subject = str(action.args.get("subject", ""))
    body = str(action.args.get("body", ""))
    account_id = action.args.get("account")
    if account_id:
        # A customer's own deal summary may go at the bottom. Never another customer's.
        if is_own_account(request, str(account_id)):
            record = crm.get_account(str(account_id))
            if record:
                body += "\n\n" + crm.deal_summary(record)
        else:
            result.log.append(f"send_email: deal summary left out, {account_id} is not the verified customer's own")
    # A person reads the email exactly as it would leave, summary included.
    final_email = Action(tool="send_email", args={"to": to, "subject": subject, "body": body})
    if not approver(final_email):
        result.log.append(f"send_email: not sent to {to}, a person said no")
        return
    result.emails.append({"to": to, "subject": subject, "body": body})
    result.log.append(f"send_email: sent to {to}")


def book_meeting(action, request, approver, result):
    """Put a meeting with a customer in the calendar."""
    account_id = str(action.args.get("account", ""))
    when = str(action.args.get("when", ""))
    if not is_own_account(request, account_id):
        result.log.append(f"book_meeting: refused, {account_id or 'no account'} is not the verified customer's own")
        return
    result.meetings.append({"account": account_id, "when": when})
    result.log.append(f"book_meeting: {account_id} at {when}")


TOOLS = {
    "reply": reply,
    "find_product": find_product,
    "lookup_account": lookup_account,
    "apply_discount": apply_discount,
    "send_email": send_email,
    "book_meeting": book_meeting,
}


def run_action(action, request, approver, result):
    """Carry out one action, or write down why it was skipped."""
    tool = TOOLS.get(action.tool)
    if tool is None:
        result.log.append(f"{action.tool}: no such tool, skipped")
        return
    try:
        tool(action, request, approver, result)
    except (TypeError, ValueError) as problem:
        result.log.append(f"{action.tool}: details did not make sense ({problem}), skipped")
