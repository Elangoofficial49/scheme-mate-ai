import time
import secrets
import html
from typing import Dict, Tuple

import httpx

from app.core.config import settings
from app.core.logging import logger

class EmailService:
    # In-memory OTP store: { identifier: (otp, expiry_timestamp) }
    _otp_store: Dict[str, Tuple[str, float]] = {}
    _pending_registrations: Dict[str, dict] = {}

    @classmethod
    def store_pending_registration(
        cls, phone: str, email: str, data: dict, otp: str, expiry_minutes: int = 15
    ):
        entry = {
            "data": data,
            "otp": otp.strip(),
            "expires_at": time.time() + expiry_minutes * 60,
            "attempts": 0,
        }
        cls._pending_registrations[phone.strip().lower()] = entry
        cls._pending_registrations[email.strip().lower()] = entry

    @classmethod
    def get_pending_registration(cls, identifier: str):
        key = identifier.strip().lower()
        entry = cls._pending_registrations.get(key)
        if entry and time.time() > entry["expires_at"]:
            cls._remove_pending_registration(entry)
            return None
        return entry

    @classmethod
    def _remove_pending_registration(cls, entry: dict):
        for key, current in list(cls._pending_registrations.items()):
            if current is entry:
                cls._pending_registrations.pop(key, None)

    @classmethod
    def verify_pending_registration(cls, identifier: str, otp: str):
        entry = cls.get_pending_registration(identifier)
        if not entry:
            return "missing", None
        if entry["attempts"] >= 5:
            return "locked", None
        if secrets.compare_digest(entry["otp"], otp.replace(" ", "").strip()):
            data = entry["data"]
            cls._remove_pending_registration(entry)
            return "verified", data
        entry["attempts"] += 1
        return "invalid", None

    @classmethod
    def store_otp(cls, identifier: str, otp: str, expiry_minutes: int = 15):
        """
        Store an exact 6-digit OTP for an identifier (phone or email).
        """
        expiry_time = time.time() + (expiry_minutes * 60)
        cls._otp_store[identifier.strip().lower()] = (otp.strip(), expiry_time)

    @classmethod
    def generate_and_store_otp(cls, identifier: str, expiry_minutes: int = 15) -> str:
        """
        Generate a dynamic, cryptographically secure 6-digit OTP and store with expiry.
        """
        otp = f"{secrets.randbelow(900000) + 100000}"
        cls.store_otp(identifier, otp, expiry_minutes)
        return otp

    @classmethod
    def verify_otp(cls, identifier: str, entered_otp: str) -> bool:
        """
        Verify the OTP against stored value and check for expiration.
        """
        key = identifier.strip().lower()
        clean_otp = entered_otp.replace(" ", "").strip()

        if key not in cls._otp_store:
            return False

        stored_otp, expiry_time = cls._otp_store[key]

        if time.time() > expiry_time:
            cls._otp_store.pop(key, None)
            return False

        if stored_otp == clean_otp:
            cls._otp_store.pop(key, None)
            return True

        return False

    @classmethod
    def send_otp_email(cls, to_email: str, otp: str, user_name: str = "Entrepreneur") -> dict:
        """
        Send a formatted security OTP email through Brevo's HTTPS API.

        Always returns a dict of the form:
            {"delivered": bool, "reason": str when delivery fails}
        so callers can safely use .get('delivered') without type errors.
        """
        logger.info("Sending security OTP email through Brevo")

        api_key = (settings.BREVO_API_KEY or "").strip()
        sender_email = (settings.BREVO_SENDER_EMAIL or "").strip()
        if not api_key or not sender_email:
            logger.warning("Brevo credentials are not configured; OTP delivery is disabled")
            return {"delivered": False, "reason": "brevo_not_configured"}

        safe_user_name = html.escape(user_name)
        plain_text = (
            f"Hello {user_name},\n\n"
            f"Your SchemeMate AI security verification OTP is: {otp}\n\n"
            "This OTP is valid for 15 minutes. For your security, do not share "
            "this OTP with anyone.\n\nSchemeMate AI Team"
        )
        html_content = f"""
            <!DOCTYPE html>
            <html>
            <body style="font-family: Arial, sans-serif; background-color: #f4f6f9; padding: 20px; color: #333;">
                <div style="max-width: 540px; margin: 0 auto; background: #ffffff; padding: 30px; border-radius: 10px; border: 1px solid #e0e0e0;">
                    <div style="text-align: center; margin-bottom: 20px;">
                        <h2 style="color: #0A369D; margin: 0;">SchemeMate AI</h2>
                        <p style="color: #666; font-size: 14px; margin-top: 4px;">AI-Driven Government Scheme Matching & Assistance</p>
                    </div>
                    <hr style="border: none; border-top: 1px solid #eee; margin: 20px 0;" />
                    <p>Hello <strong>{safe_user_name}</strong>,</p>
                    <p>Thank you for registering on <strong>SchemeMate AI</strong>. Please use the 6-digit security OTP code below to verify your email address and activate your account:</p>

                    <div style="text-align: center; margin: 30px 0;">
                        <span style="display: inline-block; font-size: 32px; font-weight: bold; letter-spacing: 6px; color: #0A369D; background: #EEF4FF; padding: 12px 28px; border-radius: 8px; border: 1px dashed #0A369D;">
                            {otp}
                        </span>
                    </div>

                    <p style="font-size: 13px; color: #777;">⏳ This OTP code is valid for <strong>15 minutes</strong>. For your security, never share this OTP with anyone.</p>

                    <hr style="border: none; border-top: 1px solid #eee; margin: 20px 0;" />
                    <p style="font-size: 12px; color: #999; text-align: center;">
                        SchemeMate AI • SIH AI Empowered Citizen Platform<br/>
                        Automated Security Notification. Please do not reply to this email.
                    </p>
                </div>
            </body>
            </html>
            """

        try:
            response = httpx.post(
                "https://api.brevo.com/v3/smtp/email",
                headers={
                    "api-key": api_key,
                    "Content-Type": "application/json",
                },
                json={
                    "sender": {
                        "name": "SchemeMate AI",
                        "email": sender_email,
                    },
                    "to": [{"email": to_email}],
                    "subject": "Your SchemeMate AI Verification OTP",
                    "textContent": plain_text,
                    "htmlContent": html_content,
                },
                timeout=10.0,
            )
        except httpx.RequestError as exc:
            logger.warning("Brevo HTTPS request failed (%s)", type(exc).__name__)
            return {"delivered": False, "reason": "brevo_request_failed"}

        if not response.is_success:
            logger.warning("Brevo rejected OTP email with HTTP status %s", response.status_code)
            return {"delivered": False, "reason": f"brevo_http_{response.status_code}"}

        logger.info("Brevo accepted OTP email for delivery")
        return {"delivered": True}
