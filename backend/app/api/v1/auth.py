import datetime
import secrets
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from typing import Optional
from sqlalchemy.orm import Session
from sqlalchemy import select
from app.core.database import get_db
from app.models.user import User, user_roles
from app.core.security import get_password_hash, verify_password, create_access_token, create_refresh_token, decode_refresh_token
from app.services.audit_service import AuditService
from app.services.email_service import EmailService

router = APIRouter(prefix="/auth", tags=["Authentication"])

class RegisterRequest(BaseModel):
    full_name: str = Field(..., example="Ramesh Kumar")
    email: EmailStr = Field(..., example="ramesh@example.com")
    phone: str = Field(..., example="9876543210")
    password: str = Field(..., min_length=6)
    aadhaar_number: Optional[str] = None
    role: str = "USER"

class LoginRequest(BaseModel):
    email: Optional[str] = None
    phone: Optional[str] = None
    password: str

class RefreshRequest(BaseModel):
    refresh_token: str

class VerifyOTPRequest(BaseModel):
    phone: str
    otp: str

class ResendOTPRequest(BaseModel):
    phone: str
    email: Optional[str] = None

class ForgotPasswordRequest(BaseModel):
    email: EmailStr

class ResetPasswordRequest(BaseModel):
    email: EmailStr
    new_password: str = Field(..., min_length=6)
    otp: Optional[str] = None

@router.post("/register")
def register(req: RegisterRequest, db: Session = Depends(get_db)):
    clean_phone = req.phone.strip()
    clean_email = str(req.email).strip().lower()
    
    # 1. Search for any existing user by phone OR email
    existing_user = db.query(User).filter(
        (User.phone == clean_phone) | (User.email == clean_email)
    ).first()

    otp = f"{secrets.randbelow(900000) + 100000}"
    hashed_pwd = get_password_hash(req.password)
    
    if existing_user:
        if existing_user.is_verified:
            if existing_user.phone == clean_phone:
                raise HTTPException(
                    status_code=400,
                    detail={"code": "USER_EXISTS", "message": "Phone number is already registered. Please login."}
                )
            else:
                raise HTTPException(
                    status_code=400,
                    detail={"code": "EMAIL_EXISTS", "message": "Email address is already registered. Please login."}
                )
        # Remove legacy unverified rows from the former registration flow.
        db.delete(existing_user)
        db.commit()

    email_result = EmailService.send_otp_email(to_email=clean_email, otp=otp, user_name=req.full_name)

    if not email_result.get("delivered"):
        EmailService._pending_registrations.pop(clean_phone.lower(), None)
        EmailService._pending_registrations.pop(clean_email, None)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "OTP_EMAIL_DELIVERY_FAILED",
                "message": "We couldn't send the verification email. Please check your email settings and try registering again.",
                "delivery_reason": email_result.get("reason", "unknown"),
            },
        )

    EmailService.store_pending_registration(
        clean_phone,
        clean_email,
        {
            "phone": clean_phone,
            "email": clean_email,
            "full_name": req.full_name,
            "aadhaar_number": req.aadhaar_number,
            "hashed_password": hashed_pwd,
        },
        otp,
    )

    return {
        "success": True,
        "message": f"Security OTP sent to your registered email address ({clean_email})",
        "data": {
            "phone": clean_phone,
            "email": clean_email,
            "otp_sent": True,
            "email_delivered": True
        }
    }

@router.post("/login")
def login(req: LoginRequest, db: Session = Depends(get_db)):
    identifier = (req.email or req.phone or "").strip()
    if not identifier:
        raise HTTPException(
            status_code=400,
            detail={"code": "INVALID_INPUT", "message": "Email is required"}
        )

    user = db.query(User).filter((User.email == identifier.lower()) | (User.phone == identifier)).first()

    clean_pwd = req.password.strip() if req.password else ""
    is_valid_pwd = bool(user and user.hashed_password and (
        verify_password(req.password, user.hashed_password) or
        verify_password(clean_pwd, user.hashed_password)
    ))

    if not user or not is_valid_pwd:
        AuditService.log_security_event(
            db, "FAILED_LOGIN", severity="MEDIUM", description=f"Failed login attempt for: {identifier}"
        )
        raise HTTPException(
            status_code=401,
            detail={"code": "INVALID_CREDENTIALS", "message": "Invalid email address or password"}
        )

    if not user.is_verified:
        raise HTTPException(
            status_code=403,
            detail={"code": "ACCOUNT_NOT_VERIFIED", "message": "Please verify your account before logging in"}
        )

    role_rows = db.execute(select(user_roles.c.role_name).where(user_roles.c.user_id == user.id)).all()
    roles = sorted({row[0] for row in role_rows} | {"USER"})
    access_token = create_access_token(user.id, roles=roles)
    refresh_token = create_refresh_token(user.id)

    AuditService.log_action(db, "LOGIN", user_id=user.id)

    return {
        "success": True,
        "message": "Login successful",
        "data": {
            "user_id": user.id,
            "email": user.email,
            "phone": user.phone,
            "full_name": user.full_name,
            "access_token": access_token,
            "refresh_token": refresh_token,
            "roles": roles
        }
    }

@router.post("/verify-otp")
def verify_otp(req: VerifyOTPRequest, db: Session = Depends(get_db)):
    entered_otp = req.otp.replace(" ", "").strip()
    clean_phone = req.phone.strip()
    
    # 1. Query user in DB
    user = db.query(User).filter((User.phone == clean_phone) | (User.email == clean_phone.lower())).first()

    if not user:
        result, pending = EmailService.verify_pending_registration(clean_phone, entered_otp)
        if result == "locked":
            raise HTTPException(status_code=429, detail={"code": "OTP_LOCKED", "message": "Too many invalid OTP attempts"})
        if result == "verified" and pending:
            user = User(
                phone=pending["phone"],
                email=pending["email"],
                aadhaar_number=pending.get("aadhaar_number"),
                hashed_password=pending["hashed_password"],
                full_name=pending["full_name"],
                is_verified=True,
                email_otp=None,
                otp_attempts=0,
            )
            try:
                db.add(user)
                db.commit()
                db.refresh(user)
            except Exception:
                db.rollback()
                raise HTTPException(status_code=409, detail={"code": "ACCOUNT_EXISTS", "message": "An account already exists with this phone or email. Please login."})
            AuditService.log_action(db, "EMAIL_OTP_VERIFIED", user_id=user.id)
            return {"success": True, "message": "Email verified and account created. Redirecting to login...", "data": {"phone": user.phone}}
        raise HTTPException(status_code=400, detail={"code": "INVALID_OTP", "message": "Invalid or expired 6-digit OTP code."})
    
    is_valid = False
    if user and user.otp_expires_at and user.otp_expires_at < datetime.datetime.utcnow():
        user.email_otp = None
        db.commit()
    elif user and user.otp_attempts >= 5:
        raise HTTPException(status_code=429, detail={"code": "OTP_LOCKED", "message": "Too many invalid OTP attempts"})
    elif user and user.email_otp and secrets.compare_digest(user.email_otp.strip(), entered_otp):
        is_valid = True
    elif EmailService.verify_otp(clean_phone, entered_otp):
        is_valid = True
    elif user and user.email and EmailService.verify_otp(user.email, entered_otp):
        is_valid = True

    if user and not is_valid:
        user.otp_attempts += 1
        db.commit()

    if is_valid:
        if user:
            user.is_verified = True
            user.email_otp = None
            user.otp_attempts = 0
            db.commit()
            AuditService.log_action(db, "EMAIL_OTP_VERIFIED", user_id=user.id)
        return {
            "success": True,
            "message": "Email security OTP verified successfully! Account created. Redirecting to login...",
            "data": {
                "phone": clean_phone
            }
        }
    raise HTTPException(status_code=400, detail={"code": "INVALID_OTP", "message": "Invalid or expired 6-digit OTP code."})

@router.post("/resend-otp")
def resend_otp(req: ResendOTPRequest, db: Session = Depends(get_db)):
    clean_phone = req.phone.strip()
    user = db.query(User).filter(User.phone == clean_phone).first()
    pending = EmailService.get_pending_registration(clean_phone)
    
    if not user and req.email:
        clean_email = req.email.strip().lower()
        user = db.query(User).filter(User.email == clean_email).first()
        pending = pending or EmailService.get_pending_registration(clean_email)

    if not user and not pending:
        raise HTTPException(
            status_code=404,
            detail={"code": "USER_NOT_FOUND", "message": "Pending registration not found. Please register again."}
        )

    otp = f"{secrets.randbelow(900000) + 100000}"
    target_email = user.email if user else pending["data"]["email"]
    target_name = user.full_name if user else pending["data"]["full_name"]
    email_result = EmailService.send_otp_email(to_email=target_email, otp=otp, user_name=target_name or "Entrepreneur")

    if email_result.get("delivered"):
        if user:
            user.email_otp = otp
            user.otp_expires_at = datetime.datetime.utcnow() + datetime.timedelta(minutes=15)
            user.otp_attempts = 0
            db.commit()
            EmailService.store_otp(user.phone, otp)
            EmailService.store_otp(user.email, otp)
            AuditService.log_action(db, "OTP_RESENT", user_id=user.id, details="Delivered: True")
        else:
            data = pending["data"]
            EmailService.store_pending_registration(data["phone"], data["email"], data, otp)

    if not email_result.get("delivered"):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "OTP_EMAIL_DELIVERY_FAILED",
                "message": "We couldn't send the verification email. Please try again later.",
                "delivery_reason": email_result.get("reason", "unknown"),
            },
        )

    return {
        "success": True,
        "message": f"A fresh 6-digit security OTP has been sent to your email ({target_email}).",
        "data": {
            "phone": user.phone if user else pending["data"]["phone"],
            "email": target_email,
            "email_delivered": True
        }
    }

@router.post("/forgot-password")
def forgot_password(req: ForgotPasswordRequest, db: Session = Depends(get_db)):
    clean_email = str(req.email).strip().lower()
    user = db.query(User).filter(User.email == clean_email).first()
    
    if not user:
        raise HTTPException(
            status_code=404,
            detail={"code": "USER_NOT_FOUND", "message": "No account found with this email address. Please register."}
        )

    otp = f"{secrets.randbelow(900000) + 100000}"
    user.email_otp = otp
    user.otp_expires_at = datetime.datetime.utcnow() + datetime.timedelta(minutes=15)
    user.otp_attempts = 0
    db.commit()

    EmailService.store_otp(clean_email, otp, expiry_minutes=15)
    email_result = EmailService.send_otp_email(to_email=clean_email, otp=otp, user_name=user.full_name or "Entrepreneur")
    AuditService.log_action(db, "PASSWORD_RESET_REQUESTED", user_id=user.id)

    return {
        "success": True,
        "message": f"A 6-digit password reset OTP has been sent to {clean_email}.",
        "data": {
            "email": clean_email,
            "email_delivered": email_result.get("delivered", False)
        }
    }

@router.post("/reset-password")
def reset_password(req: ResetPasswordRequest, db: Session = Depends(get_db)):
    clean_email = str(req.email).strip().lower()
    user = db.query(User).filter(User.email == clean_email).first()

    if not user:
        raise HTTPException(
            status_code=404,
            detail={"code": "USER_NOT_FOUND", "message": "No account found with this email address."}
        )

    if req.otp:
        clean_otp = req.otp.replace(" ", "").strip()
        is_valid = False
        if user.otp_expires_at and user.otp_expires_at < datetime.datetime.utcnow():
            raise HTTPException(status_code=400, detail={"code": "OTP_EXPIRED", "message": "OTP has expired. Please request a new one."})
        elif user.email_otp and secrets.compare_digest(user.email_otp.strip(), clean_otp):
            is_valid = True
        elif EmailService.verify_otp(clean_email, clean_otp):
            is_valid = True

        if not is_valid:
            raise HTTPException(status_code=400, detail={"code": "INVALID_OTP", "message": "Invalid OTP code entered."})

    new_hash = get_password_hash(req.new_password)
    user.hashed_password = new_hash
    user.email_otp = None
    user.otp_attempts = 0
    user.is_verified = True
    db.commit()

    AuditService.log_action(db, "PASSWORD_RESET_SUCCESS", user_id=user.id)

    return {
        "success": True,
        "message": "Password updated successfully! You can now log in with your new password."
    }

@router.post("/refresh")
def refresh(req: RefreshRequest, db: Session = Depends(get_db)):
    payload = decode_refresh_token(req.refresh_token)
    if not payload:
        raise HTTPException(status_code=401, detail={"code": "INVALID_REFRESH_TOKEN", "message": "Refresh token is invalid or expired"})
    
    user_id = payload.get("sub")
    role_rows = db.execute(select(user_roles.c.role_name).where(user_roles.c.user_id == user_id)).all()
    roles = sorted({row[0] for row in role_rows} | {"USER"})
    new_access_token = create_access_token(user_id, roles=roles)
    new_refresh_token = create_refresh_token(user_id)
    return {
        "success": True,
        "data": {
            "access_token": new_access_token,
            "refresh_token": new_refresh_token
        }
    }

@router.post("/logout")
def logout():
    return {"success": True, "message": "Logged out successfully"}
