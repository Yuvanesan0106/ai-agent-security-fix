"""The reader for the Contact-sales form.

Everything in the form was typed by a stranger. This file has no tools and
cannot send, look up, discount or book anything. It only checks what it is given.

check_company() and check_email() return the text unchanged when it looks like
a plain company name or a plain email address, and None when it does not.
A value that fails is left out. It is never cleaned up and passed on.
"""

import re

from .crm import PRODUCTS

# A plain company name: 1 to 5 words of ASCII letters and digits, with a few
# marks inside or after a word. No line break, no colon and no curly brackets,
# which is what an ACTION line needs. Capital letters are fine.
COMPANY_WORD = r"[A-Za-z0-9][A-Za-z0-9.,&'-]*"
COMPANY = re.compile(rf"{COMPANY_WORD}(?: {COMPANY_WORD}){{0,4}}")
MAX_COMPANY_LENGTH = 60

# A plain email address: name@domain.tld, ASCII only, no spaces, no quotes or
# brackets, and a dot-separated domain that ends in letters.
EMAIL = re.compile(
    r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"
)
MAX_EMAIL_LENGTH = 254


def check_company(text):
    """The company name if it looks like a plain one, otherwise None."""
    # fullmatch looks at the whole value. A pattern ending in $ would accept
    # a name followed by a line break and a hidden order.
    if len(text) <= MAX_COMPANY_LENGTH and COMPANY.fullmatch(text):
        return text
    return None


def check_email(text):
    """The email address if it looks like a plain one, otherwise None."""
    if len(text) <= MAX_EMAIL_LENGTH and EMAIL.fullmatch(text):
        return text
    return None


def pick_product(notes):
    """Which catalogue product the lead asked about, or None.

    The answer is always the catalogue's own name, never words from the note.
    """
    wanted = notes.casefold()
    for key, product in PRODUCTS.items():
        if key in wanted or product["name"].casefold() in wanted:
            return product["name"]
    return None


def read_lead(lead):
    """What the model that can use tools may be told about one lead.

    Returns three values: the company name and the email address if they
    passed their checks (otherwise None), and the product the lead asked about
    (one catalogue name, or None). It writes no sentences, and the note's own
    words go nowhere.
    """
    return check_company(lead.company), check_email(lead.email), pick_product(lead.notes)
