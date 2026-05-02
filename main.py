import sys
from dotenv import load_dotenv

load_dotenv()

from state import load_state, save_state
from gmail_client import (
    get_gmail_service,
    ensure_label,
    fetch_emails,
    get_email_details,
    apply_label,
    move_to_trash,
    LABEL_CRITICAL,
    LABEL_MEDIUM,
)
from classifier import classify_emails_batch

BATCH_SIZE = 20  # emails per Claude call
FIRST_RUN_LIMIT = 200
SUBSEQUENT_RUN_LIMIT = 500


def run():
    print("Email Agent starting...\n")

    state = load_state()
    is_first_run = state["last_processed_after"] is None

    print("Connecting to Gmail...")
    service = get_gmail_service()

    print("Ensuring labels exist...")
    critical_id = ensure_label(service, LABEL_CRITICAL)
    medium_id = ensure_label(service, LABEL_MEDIUM)

    if is_first_run:
        print(f"First run — fetching latest {FIRST_RUN_LIMIT} emails...")
        stubs = fetch_emails(service, max_results=FIRST_RUN_LIMIT)
    else:
        after = state["last_processed_after"]
        print(f"Fetching emails newer than last run (since timestamp {after})...")
        stubs = fetch_emails(service, after_timestamp=after, max_results=SUBSEQUENT_RUN_LIMIT)

    if not stubs:
        print("No new emails to process.")
        return

    print(f"Fetched {len(stubs)} email stubs. Loading details...\n")

    emails = []
    for i, stub in enumerate(stubs):
        if (i + 1) % 25 == 0:
            print(f"  {i + 1}/{len(stubs)} details loaded...")
        try:
            emails.append(get_email_details(service, stub["id"]))
        except Exception as exc:
            print(f"  Warning: could not load details for {stub['id']}: {exc}")

    if not emails:
        print("No email details could be loaded.")
        return

    # Track the newest timestamp for state (emails come newest-first from Gmail)
    newest_timestamp = max(e["internal_date"] for e in emails)

    # Classify in batches
    print(f"\nClassifying {len(emails)} emails with Gemini ({BATCH_SIZE} per batch)...\n")
    classifications: dict[str, dict] = {}

    total_batches = (len(emails) + BATCH_SIZE - 1) // BATCH_SIZE
    for batch_num, start in enumerate(range(0, len(emails), BATCH_SIZE), start=1):
        batch = emails[start : start + BATCH_SIZE]
        print(f"  Batch {batch_num}/{total_batches} ({len(batch)} emails)...")
        try:
            results = classify_emails_batch(batch)
            for item in results:
                idx = item["index"] - 1
                if 0 <= idx < len(batch):
                    classifications[batch[idx]["id"]] = {
                        "category": item["category"],
                        "reason": item.get("reason", ""),
                    }
        except Exception as exc:
            print(f"  Warning: classification failed for batch {batch_num}: {exc}")
            for email in batch:
                classifications[email["id"]] = {"category": "MEDIUM", "reason": "classification error — defaulted to Medium"}

    # Apply Gmail actions
    print("\nApplying labels and moving emails...\n")
    counts = {"CRITICAL": 0, "MEDIUM": 0, "TRIVIAL": 0, "errors": 0}
    critical_emails: list[dict] = []

    for email in emails:
        clf = classifications.get(email["id"], {"category": "MEDIUM", "reason": ""})
        category = clf["category"]
        try:
            if category == "CRITICAL":
                apply_label(service, email["id"], critical_id)
                counts["CRITICAL"] += 1
                critical_emails.append({**email, "reason": clf["reason"]})
            elif category == "MEDIUM":
                apply_label(service, email["id"], medium_id)
                counts["MEDIUM"] += 1
            else:
                move_to_trash(service, email["id"])
                counts["TRIVIAL"] += 1
        except Exception as exc:
            print(f"  Error processing '{email['subject'][:50]}': {exc}")
            counts["errors"] += 1

    # Persist state — next run starts from just after the newest email we saw
    save_state({"last_processed_after": newest_timestamp + 1})

    # Summary
    total = counts["CRITICAL"] + counts["MEDIUM"] + counts["TRIVIAL"]
    print("=" * 54)
    print("  SUMMARY")
    print("=" * 54)
    print(f"  Total processed : {total}")
    print(f"  Critical        : {counts['CRITICAL']}  (labeled '{LABEL_CRITICAL}')")
    print(f"  Medium          : {counts['MEDIUM']}  (labeled '{LABEL_MEDIUM}')")
    print(f"  Trivial         : {counts['TRIVIAL']}  (moved to Trash)")
    if counts["errors"]:
        print(f"  Errors          : {counts['errors']}")
    print("=" * 54)

    if critical_emails:
        print(f"\nCRITICAL emails — review these first:\n")
        for e in critical_emails:
            subject = e["subject"][:60]
            sender = e["from"][:45]
            print(f"  • {subject}")
            print(f"    From   : {sender}")
            print(f"    Reason : {e['reason']}")
            print()

    print("Done. Run again to process new emails since this run.")


if __name__ == "__main__":
    run()
