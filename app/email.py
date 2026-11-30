# services/email.py
from django.core.exceptions import ValidationError
import base64
import html
import logging
import requests
import msal

from configs.app_settings import *

# LOGGER = logging.getLogger("django")

MAX_ATTACHMENT_BYTES = 2.5 * 1024 * 1024  # 2.5 MB
ALLOWED_CONTENT_TYPES = {
    "application/pdf",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.oasis.opendocument.text",
    "image/png",
    "image/jpeg",
    "text/plain",
}


def get_default_body(request_data) -> str:
    first_name = html.escape(request_data["first_name"])
    last_name = html.escape(request_data["last_name"])
    organisation = html.escape(request_data["organisation"])
    sender = html.escape(request_data["sender"])
    message = html.escape(request_data["message"]).replace("\n", "<br>")

    return f"""
    <html>
      <body>
        <b>Requestor name: </b>{first_name} {last_name}<br>
        <b>Requestor organisation: </b>{organisation}<br>
        <b>Requestor email: </b>{sender}<br>
        <b>Requestor message: </b><br>
        {message}
      </body>
    </html>
    """


def send_contact_email(request_data, body, cc_emails=None, request_files=None):
    app = msal.ConfidentialClientApplication(
        AZURE_CLIENT_ID,
        authority=f"https://login.microsoftonline.com/{AZURE_TENANT_ID}",
        client_credential=AZURE_CLIENT_SECRET,
    )

    result = app.acquire_token_for_client(
        scopes=["https://graph.microsoft.com/.default"]
    )
    if "access_token" not in result:
        raise RuntimeError(
            result.get("error_description", "Graph token request failed")
        )

    if not cc_emails:
        cc_emails = [request_data["sender"]]

    message = {
        "message": {
            "subject": html.escape(request_data["subject"]),
            "body": {
                "contentType": "HTML",
                "content": body,
            },
            "from": {"emailAddress": {"address": CONTACT_FROM_ADDRESS}},
            "toRecipients": [{"emailAddress": {"address": CONTACT_TO_ADDRESS}}],
            "replyTo": [{"emailAddress": {"address": email}} for email in cc_emails],
            "ccRecipients": [
                {"emailAddress": {"address": email}} for email in cc_emails
            ],
        },
        "saveToSentItems": True,
    }

    # LOGGER.debug(request_files)
    # LOGGER.debug(request_data)

    if request_files and request_files["cv"] is not None:
        message["message"]["attachments"] = [
            cv_attachment_from_upload(request_files["cv"])
        ]

    message["message"]["replyTo"] = [
        {"emailAddress": {"address": email}} for email in cc_emails
    ]

    response = requests.post(
        f"https://graph.microsoft.com/v1.0/users/{CONTACT_FROM_ADDRESS}/sendMail",
        headers={
            "Authorization": f"Bearer {result['access_token']}",
            "Content-Type": "application/json",
        },
        json=message,
        timeout=15,
    )

    response.raise_for_status()


def cv_attachment_from_upload(uploaded_file):
    if uploaded_file.size > MAX_ATTACHMENT_BYTES:
        raise ValidationError("Attachment is too large.")

    content_type = uploaded_file.content_type or "application/octet-stream"
    if content_type not in ALLOWED_CONTENT_TYPES:
        raise ValidationError("Attachment type is not allowed.")

    data = uploaded_file.read()
    if len(data) > MAX_ATTACHMENT_BYTES:
        raise ValidationError("Attachment is too large.")

    return {
        "@odata.type": "#microsoft.graph.fileAttachment",
        "name": "CV principal secondary user.pdf",
        "contentType": content_type,
        "contentBytes": base64.b64encode(data).decode("ascii"),
    }
