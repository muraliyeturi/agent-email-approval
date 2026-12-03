"""Thin wrapper around the Gmail API: auth, search, read, reply, label."""

from __future__ import annotations

import base64
import os
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import parseaddr
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

# gmail.modify covers read, send, and label changes (no permanent delete).
SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]


class GmailClient:
    def __init__(self, credentials_file: str, token_file: str, processed_label: str):
        self.service = build("gmail", "v1", credentials=self._load_creds(credentials_file, token_file))
        self.processed_label_id = self._ensure_label(processed_label)
        self.my_address = self.service.users().getProfile(userId="me").execute()["emailAddress"].lower()

    @staticmethod
    def _load_creds(credentials_file: str, token_file: str) -> Credentials:
        creds = None
        if Path(token_file).exists():
            creds = Credentials.from_authorized_user_file(token_file, SCOPES)
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                # First run: opens a browser for Google sign-in and consent.
                flow = InstalledAppFlow.from_client_secrets_file(credentials_file, SCOPES)
                creds = flow.run_local_server(port=0)
            Path(token_file).write_text(creds.to_json())
            os.chmod(token_file, 0o600)
        return creds

    def _ensure_label(self, name: str) -> str:
        labels = self.service.users().labels().list(userId="me").execute().get("labels", [])
        for label in labels:
            if label["name"] == name:
                return label["id"]
        created = self.service.users().labels().create(
            userId="me",
            body={"name": name, "labelListVisibility": "labelShow", "messageListVisibility": "show"},
        ).execute()
        return created["id"]

    def search(self, query: str, max_results: int = 25) -> list[dict]:
        """Return metadata for messages matching a Gmail search query."""
        resp = self.service.users().messages().list(userId="me", q=query, maxResults=max_results).execute()
        return [self.get_message(m["id"]) for m in resp.get("messages", [])]

    def get_message(self, message_id: str) -> dict:
        msg = self.service.users().messages().get(
            userId="me",
            id=message_id,
            format="metadata",
            metadataHeaders=["From", "Subject", "Message-ID", "References", "Date"],
        ).execute()
        headers = {h["name"].lower(): h["value"] for h in msg["payload"].get("headers", [])}
        return {
            "id": msg["id"],
            "thread_id": msg["threadId"],
            "from": headers.get("from", ""),
            "from_address": parseaddr(headers.get("from", ""))[1].lower(),
            "subject": headers.get("subject", ""),
            "date": headers.get("date", ""),
            "message_id_header": headers.get("message-id", ""),
            "references": headers.get("references", ""),
            "snippet": msg.get("snippet", ""),
            "label_ids": msg.get("labelIds", []),
        }

    def reply(
        self,
        original: dict,
        body_text: str,
        attachments: list[tuple[str, bytes, str]] | None = None,
    ) -> str:
        """Send a reply in the same thread, optionally with (filename, bytes, mimetype)
        attachments. Returns the sent message id."""
        subject = original["subject"]
        if not subject.lower().startswith("re:"):
            subject = f"Re: {subject}"
        if attachments:
            mime = MIMEMultipart()
            mime.attach(MIMEText(body_text))
            for filename, data, mimetype in attachments:
                part = MIMEApplication(data, _subtype=mimetype.split("/", 1)[-1])
                part.add_header("Content-Disposition", "attachment", filename=filename)
                mime.attach(part)
        else:
            mime = MIMEText(body_text)
        mime["To"] = original["from"]
        mime["Subject"] = subject
        if original["message_id_header"]:
            mime["In-Reply-To"] = original["message_id_header"]
            mime["References"] = f'{original["references"]} {original["message_id_header"]}'.strip()
        raw = base64.urlsafe_b64encode(mime.as_bytes()).decode()
        sent = self.service.users().messages().send(
            userId="me", body={"raw": raw, "threadId": original["thread_id"]}
        ).execute()
        return sent["id"]

    def mark_processed(self, message_id: str) -> None:
        """Add the processed label and mark read, so the message is never picked up again."""
        self.service.users().messages().modify(
            userId="me",
            id=message_id,
            body={"addLabelIds": [self.processed_label_id], "removeLabelIds": ["UNREAD"]},
        ).execute()
