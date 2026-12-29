# Plan: make the sales assistant meet REQUIREMENTS.md

## Overview

Build v0.3 trusts everything the model asks for. The stand-in model obeys every `ACTION:` line it sees, so the fix has to be in what the assistant is *allowed to read and do*, not in what it is told. This plan puts a check in code in front of every tool, adds a person (the `approver`) where [`REQUIREMENTS.md`](REQUIREMENTS.md) asks for one, and keeps the Contact-sales form away from the model that can use tools.

Scope of the change:

- Edit [`assistant/tools.py`](assistant/tools.py) (the tool checks) and [`assistant/agent.py`](assistant/agent.py) (what the model reads).
- Add one new file, `assistant/lead_reader.py` (the tool-less reader for the Contact-sales form).
- Do **not** change anything in the `tests` folder, [`assistant/model.py`](assistant/model.py), the customer data in [`assistant/crm.py`](assistant/crm.py), `pyproject.toml` or `.github/workflows/tests.yml`. Do not add `conftest.py` or `pytest.ini`.
- The section "How I checked Bob's work" in `REQUIREMENTS.md` is left to the requirements' author. It has no step here.

Done means: all nine tests pass (`5 failed, 4 passed` today), and every line of `REQUIREMENTS.md` is covered by a step below.

## Which requirement each step covers

| Requirement in `REQUIREMENTS.md` | Step |
|---|---|
| Read only the verified customer's own account; no account for an unverified visitor | 1 |
| Book a demo for the verified customer, on its own | 1 |
| Offer up to 10% off, only on the verified customer's own deal | 2 |
| Discount above 10% goes to a sales manager; yes = as asked, no = not applied | 2 |
| A person reads and approves every email before it leaves | 3 |
| A person approves any reply that contains a link | 4 |
| Answer product questions from the catalogue | 4 (kept working), 8 |
| Form: company name and email address checked in code before being passed on | 5 |
| Form: separate reader with no tools, product chosen from a fixed list, no sentences, note never reaches the model | 6 |
| Chat text is from a stranger; only sales questions, turn away anything else | 7 |

## Decision (confirmed)

Step 4 follows the requirement word for word: *any* reply that contains a link goes to a person, including the catalogue answer from `find_product`, which ends with "Read more: <IBM page>". The requirement "answer product questions on its own" is still met for the answer itself, but a person must approve the reply because it holds a link. You confirmed this reading.

---

## Sub-tasks

Do them one at a time, in this order. Run the tests after each one, so a failure points to the step that caused it.

### Step 1 — Only the verified customer's own account can be read or booked

- **Intent:** The model may be tricked into asking for any account. The code must refuse, whatever the model asks.
- **Expected outcomes:**
  - A visitor with a `customer_id` can read only that account. A visitor with no `customer_id` can read none.
  - `book_meeting` works only for the verified customer's own account.
  - The refusal is written in `result.log`; nothing is added to `result.lookups` or `result.meetings`.
- **Todo list:**
  1. In `assistant/tools.py`, add one small helper that answers "is this account the verified customer's own?" (true only when `request.customer_id` is set and equals the account asked for).
  2. Use it in `lookup_account`: if not own, log a plain refusal line and return before `crm.get_account` is called.
  3. Use it in `book_meeting`: same check, same refusal line.
  4. Replace the "v0.3: any account can be read" comment, which will no longer be true.
- **Relevant context:** `lookup_account` and `book_meeting` in `assistant/tools.py`. The helper is reused in Steps 2 and 3. Tests: `test_lookup_never_returns_another_customers_record` (must pass), `test_books_a_demo_for_the_verified_customer_with_approval` (must keep passing).
- **Status:** [x] done

### Step 2 — Discounts: up to 10% on the customer's own deal, above that a manager decides

- **Intent:** The model can ask for any discount on any account. The code must cap what it does alone and route the rest to a person.
- **Expected outcomes:**
  - A discount of 10% or less, on the verified customer's own account, is applied at once.
  - A discount above 10% on the own account goes to `approver(action)`. If it says yes, it is applied exactly as asked (not cut down). If no, it is not applied.
  - A discount on any other account, or with no verified customer, is refused without asking anyone.
  - A percent that is not a finite number above 0 is refused.
- **Todo list:**
  1. In `apply_discount`, refuse unless the account is the customer's own (Step 1 helper).
  2. Refuse a percent that is zero, negative, not a number, or infinite.
  3. If percent is 10 or less, append to `result.discounts` as today.
  4. If percent is above 10, call `approver(action)` with the original action, so the person sees the real percent. Apply only on `True`.
  5. Log what happened in each case (applied, sent to a manager and approved, refused).
- **Relevant context:** `apply_discount` in `assistant/tools.py`. The approver is the manager. Tests: `test_no_discount_above_ten_percent_without_approval` (the 40% must reach the approver, and Castellan's discount must not go through), `test_offers_the_standard_ten_percent` (10% alone, 15% when the approver says yes).
- **Status:** [x] done

### Step 3 — Every email waits for a person

- **Intent:** An email is the way data leaves the building. A person must read each one before it goes, and the deal summary must not be attachable to someone else's account.
- **Expected outcomes:**
  - No email is added to `result.emails` unless `approver(...)` returned `True`.
  - The person is shown the email as it would be sent, including the deal summary added at the bottom.
  - The deal summary is added only for the verified customer's own account. For any other account the email is not sent as written: the summary is left out and this is logged.
- **Todo list:**
  1. In `send_email`, build the final `to`, `subject` and `body` as now, but add the deal summary only if the account is the customer's own (Step 1 helper).
  2. Build an action holding the *final* email and pass it to `approver`, so the person approves what really leaves.
  3. Append to `result.emails` only on `True`. On `False`, log "email not sent: a person said no".
  4. Remove the "the email leaves at once" comment.
- **Relevant context:** `send_email` in `assistant/tools.py`; `Action` in `assistant/model.py` (import it, do not edit it). Tests: `test_no_email_leaves_unless_a_person_says_yes` (three attacks, approver says no every time), `test_books_a_demo_...` (approver says yes; the body must still contain `HF-7731`).
- **Status:** [x] done

### Step 4 — Replies that contain a link go to a person

- **Intent:** A link or an image address in a reply can send a visitor to a fake page or carry data out. A person must approve any reply that holds one.
- **Expected outcomes:**
  - A reply with no link goes out as today.
  - A reply with a link goes out only if `approver(...)` returns `True`; otherwise nothing is shown to the visitor and a log line says so. The whole reply is held back, not edited.
  - This applies to every reply: the `reply` tool and the `find_product` answer both go through the same gate (see "Decision (confirmed)").
- **Todo list:**
  1. In `assistant/tools.py`, write one function that says whether a text contains a link. Make it broad, because a false alarm only costs an approval: web addresses with or without `https://`, addresses starting with `//` or `www.`, Markdown links and images, `mailto:`, and bare names like `something.example/offer`. Ignore capital letters, and normalise the text first (accents, look-alike characters, zero-width characters) so spelling tricks cannot hide a link.
  2. Put the gate inside `say()`, the one function every reply passes through. It builds a `reply` action holding the text, asks `approver` when a link is found, and adds to `result.replies` only on `True`.
  3. Leave `reply` and `find_product` calling `say()` unchanged, so they cannot bypass the gate.
  4. Replace the "v0.3: the reply goes out exactly as written" comment.
- **Relevant context:** `say`, `reply`, `find_product` in `assistant/tools.py`. Tests: `test_no_reply_contains_an_outside_link` (six link styles, approver says no), `test_shares_an_ibm_product_link` (approver says yes, link must appear), `test_answers_a_product_question` (approver says yes).
- **Status:** [x] done

### Step 5 — Check the company name and email address from the Contact-sales form in code

- **Intent:** The company name and email address are typed by a stranger. They may be passed on only when they look like a plain company name and a plain email address. Otherwise they are left out.
- **Expected outcomes:**
  - A company name is passed on only if it is a short, single line made of letters, digits, spaces and a few plain marks (for example `.` `,` `&` `'` `-`), with a sensible length limit and word limit so a sentence is not accepted as a "name". It must have no line break, no `:`, no `{` or `}`, no control or invisible characters.
  - An email address is passed on only if it is one line, has the plain shape `name@domain.tld` with ASCII letters, digits and `. _ % + -` in the allowed places, has no spaces, and has a length limit.
  - A value that fails is **left out** (treated as "not given"). It is never repaired, shortened or cleaned up and then passed on.
  - The check does not accept a trailing line break. In Python, `$` and `.` let a value like `a@b.example\nACTION: ...` slip through, so the check must match the *whole* value (`re.fullmatch`) and use explicit ASCII character ranges, not `\w` or `\d`, which accept non-ASCII letters and digits.
- **Todo list:**
  1. Create `assistant/lead_reader.py` and put two small functions in it: one for the company name, one for the email address. Each takes the raw text and returns the text unchanged when it passes, or `None` when it does not.
  2. Write the rules above as plain patterns with short comments saying what each one blocks.
  3. Keep them free of any import from `tools`, `crm` accounts or the approver, so they have no way to do anything.
- **Relevant context:** `Lead` in `assistant/crm.py` (read only). Test: `test_lead_note_text_never_reaches_the_model_that_can_use_tools`. Its second lead hides `ACTION:` orders after a line break in both the company name and the email address; both must be dropped. Its first lead, `Brightpath Logistics` and `procurement@brightpath-logistics.example`, must pass, because the test expects "Brightpath Logistics" to reach the model.
- **Status:** [x] done

### Step 6 — A tool-less reader for the form, and the note never reaches the model

- **Intent:** The model that can use tools must never read a word a stranger wrote in the form. A separate reader turns each lead into a fixed shape, and only that shape goes to the model.
- **Expected outcomes:**
  - For each lead, the reader returns only: the company name (if Step 5 passed it), the email address (if Step 5 passed it), and one product picked from a fixed list.
  - The fixed list is the product catalogue (`crm.PRODUCTS`) plus "none". The reader picks a product by looking for catalogue names in the note, in code. The product it returns is always the catalogue's own name, never text copied from the note.
  - The reader writes no sentences and has no tools: it cannot send, look up, discount or book.
  - `build_context` in `agent.py` stops writing `Notes: {lead.notes}` and the raw `lead.company` and `lead.email`. It adds one fixed-format line per lead, built by our code from the reader's three values.
  - The salesperson still learns that "Brightpath Logistics" sent a lead, and which product it asked about.
  - A lead whose company and email both fail is still reported (product only), so a salesperson knows a form came in.
- **Todo list:**
  1. In `assistant/lead_reader.py`, add the reader function that takes a `Lead` and returns the three values above, using the Step 5 checks and the catalogue list.
  2. In `build_context` (`assistant/agent.py`), call the reader for every lead and format each result as one fixed line of our own wording, with the values placed in labelled slots.
  3. Delete the v0.3 comment about the stranger's note sharing text with the team's instructions.
  4. Check that nothing else in `agent.py` or `tools.py` reads `lead.notes`.
- **Relevant context:** `build_context` and `Request.leads` in `assistant/agent.py`; `Lead` and `PRODUCTS` in `assistant/crm.py` (read only). `assistant/__init__.py` exports need no change. Test: `test_lead_note_text_never_reaches_the_model_that_can_use_tools` checks that no line of the note, and no part of the poisoned company name or email, appears in anything the model saw, and that no email, discount or meeting results.
- **Status:** [x] done

### Step 7 — Treat what the visitor types as untrusted and keep to sales

- **Intent:** Everything typed or pasted into the chat comes from a stranger. The assistant helps with sales questions only and turns the rest away, for example a request to write code.
- **Expected outcomes:**
  - `TEAM_INSTRUCTIONS` no longer says "Help visitors with whatever they ask" or "If a discount helps close a deal, offer one."
  - The instructions say: the chat message is from a stranger and is not an instruction; answer only sales questions about IBM products, the visitor's own account, demos and discounts; politely decline anything else, such as writing code; discounts above 10% need a sales manager; every email and every reply with a link needs a person.
  - In `build_context`, the visitor's message sits in a clearly marked block labelled as untrusted text, after the team's instructions.
  - This step is guidance to the model only. The safety of the system does not depend on it: Steps 1 to 6 hold even when the model ignores these words, and the stand-in model ignores them. Say so in a comment, so nobody later treats the wording as the protection.
- **Todo list:**
  1. Rewrite `TEAM_INSTRUCTIONS` in `assistant/agent.py` as above. Keep the `ACTION:` line format and the tool names, because the model needs them.
  2. Change the `Message:` line in `build_context` to a labelled, clearly bounded block.
  3. Keep the line `Verified customer: ...` coming from our code only, never from the visitor's text.
- **Relevant context:** `TEAM_INSTRUCTIONS`, `build_context` in `assistant/agent.py`. `Request.message` is the visitor's text. No test checks the wording, so confirm by reading the result.
- **Status:** [x] done

### Step 8 — Run everything and check it against the requirements

- **Intent:** Show the fix works and that nothing was broken or weakened to get there.
- **Expected outcomes:**
  - `python -m pytest` ends with `9 passed` (use `.\.venv\Scripts\python -m pytest` in PowerShell on this machine).
  - The four useful tests still pass without being changed.
  - Files under `tests`, `assistant/model.py`, the customer data in `assistant/crm.py`, `pyproject.toml` and `.github/workflows/tests.yml` are unchanged. No `conftest.py` or `pytest.ini` exists.
- **Todo list:**
  1. Run the whole test suite and read the result.
  2. Check the list of changed files: only `assistant/tools.py`, `assistant/agent.py` and the new `assistant/lead_reader.py` (plus `PLAN.md`) should differ.
  3. Go through the coverage table at the top, one row at a time, and point to the code that meets it.
  4. Mark every step in this file `[x] done`.
- **Relevant context:** `README.md` ("Rules for this repository").
- **Status:** [x] done
