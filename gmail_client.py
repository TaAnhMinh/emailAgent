from pathlib import Path
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]
TOKEN_FILE = Path(__file__).parent / "token.json"
CREDENTIALS_FILE = Path(__file__).parent / "credentials.json"

LABEL_CRITICAL = "Critical"
LABEL_MEDIUM = "Medium"


def get_gmail_service():
    creds = None
    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_FILE), SCOPES)
            creds = flow.run_local_server(port=0)
        with open(TOKEN_FILE, "w") as f:
            f.write(creds.to_json())
    return build("gmail", "v1", credentials=creds)


def ensure_label(service, label_name: str) -> str:
    """Get or create a Gmail label and return its ID."""
    results = service.users().labels().list(userId="me").execute()
    for label in results.get("labels", []):
        if label["name"] == label_name:
            return label["id"]
    result = service.users().labels().create(
        userId="me",
        body={
            "name": label_name,
            "labelListVisibility": "labelShow",
            "messageListVisibility": "show",
        },
    ).execute()
    return result["id"]


def fetch_emails(service, after_timestamp: int = None, max_results: int = 200) -> list:
    """
    Fetch email message stubs.
    - First run (after_timestamp=None): returns the latest max_results emails.
    - Subsequent runs: returns all emails newer than after_timestamp (Unix seconds).
    """
    query = f"after:{after_timestamp}" if after_timestamp else ""
    messages = []
    page_token = None

    while True:
        kwargs: dict = {"userId": "me", "maxResults": min(500, max_results - len(messages))}
        if query:
            kwargs["q"] = query
        if page_token:
            kwargs["pageToken"] = page_token

        result = service.users().messages().list(**kwargs).execute()
        batch = result.get("messages", [])
        messages.extend(batch)

        page_token = result.get("nextPageToken")
        if not page_token or len(messages) >= max_results:
            break

    return messages[:max_results]


def get_email_details(service, message_id: str) -> dict:
    """Return subject, sender, snippet, and internal date for one message."""
    msg = service.users().messages().get(
        userId="me",
        id=message_id,
        format="metadata",
        metadataHeaders=["Subject", "From", "Date"],
    ).execute()

    headers = {h["name"]: h["value"] for h in msg.get("payload", {}).get("headers", [])}

    return {
        "id": message_id,
        "subject": headers.get("Subject", "(no subject)"),
        "from": headers.get("From", "(unknown sender)"),
        "snippet": msg.get("snippet", ""),
        # internalDate is milliseconds; convert to seconds for state storage and queries
        "internal_date": int(msg.get("internalDate", 0)) // 1000,
    }


def apply_label(service, message_id: str, label_id: str):
    service.users().messages().modify(
        userId="me",
        id=message_id,
        body={"addLabelIds": [label_id]},
    ).execute()


def move_to_trash(service, message_id: str):
    service.users().messages().trash(userId="me", id=message_id).execute()
