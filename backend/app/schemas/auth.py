from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class RegisterRequest(BaseModel):
    """Inscription marchand.

    Un commerçant qui utilise uniquement WhatsApp n'a besoin ni d'e-mail ni de
    mot de passe : le numéro prouvé par OTP suffit (voir /auth/otp/*).
    """

    model_config = ConfigDict(extra="forbid")

    email: str | None = Field(default=None, max_length=255)
    password: str | None = Field(default=None, min_length=8, max_length=128)
    display_name: str | None = Field(default=None, max_length=120)
    phone_number: str | None = Field(default=None, max_length=32)
    business_name: str | None = Field(default=None, max_length=160)
    business_sector: str | None = Field(default=None, max_length=64)
    city: str | None = Field(default=None, max_length=120)
    accept_terms: bool = False

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        email = value.strip().lower()
        if "@" not in email or email.startswith("@") or email.endswith("@"):
            raise ValueError("Invalid email address")
        return email

    @model_validator(mode="after")
    def require_identity(self) -> "RegisterRequest":
        if not self.email and not self.phone_number:
            raise ValueError("Un e-mail ou un numéro de téléphone est requis")
        return self

    @field_validator("phone_number")
    @classmethod
    def normalize_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = "".join(ch for ch in value if ch.isdigit() or ch == "+").strip()
        return cleaned or None


class OtpRequest(BaseModel):
    """Demande de code de connexion par numéro."""

    model_config = ConfigDict(extra="forbid")

    phone_number: str = Field(..., min_length=4, max_length=32)


class OtpVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phone_number: str = Field(..., min_length=4, max_length=32)
    code: str = Field(..., pattern=r"^[0-9]{6}$", min_length=6, max_length=6)


class PhoneChangeConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phone_number: str = Field(..., min_length=4, max_length=32)
    code: str = Field(..., pattern=r"^[0-9]{6}$", min_length=6, max_length=6)


class EmailChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=3, max_length=255)
    password: str | None = Field(default=None, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        email = value.strip().lower()
        if "@" not in email or email.startswith("@") or email.endswith("@"):
            raise ValueError("Invalid email address")
        return email


class EmailChangeConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    email: str = Field(..., min_length=3, max_length=255)
    code: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        email = value.strip().lower()
        if "@" not in email or email.startswith("@") or email.endswith("@"):
            raise ValueError("Invalid email address")
        return email


class ForgotPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=3, max_length=255)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        email = value.strip().lower()
        if "@" not in email or email.startswith("@") or email.endswith("@"):
            raise ValueError("Invalid email address")
        return email


class ResetPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(..., min_length=1, max_length=4096)
    new_password: str = Field(..., min_length=8, max_length=128)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class GoogleLoginRequest(BaseModel):
    """Échange du code OAuth Google contre une session BizSense.

    ``code_verifier`` provient de la paire PKCE générée par le frontend.
    ``accept_terms`` n'est utilisé que si aucun compte n'existe encore pour
    l'e-mail Google vérifié.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    code: str = Field(..., min_length=1, max_length=4096)
    code_verifier: str = Field(..., min_length=43, max_length=128)
    redirect_uri: str = Field(..., min_length=1, max_length=2048)
    accept_terms: bool = False


class TokenResponse(BaseModel):
    # Absent en mode cookie : le navigateur ne reçoit jamais le jeton de
    # session, qui reste dans un cookie HttpOnly.
    access_token: str | None = None
    token_type: str = "bearer"
    expires_in: int


class PhoneVerificationConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(..., pattern=r"^[0-9]{6}$", min_length=6, max_length=6)


class PreferencesUpdate(BaseModel):
    """Préférences modifiables par le marchand, sans données inutiles."""

    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, max_length=120)
    preferred_locale: str | None = Field(default=None, max_length=16)


class UserRead(BaseModel):
    id: str
    email: str | None = None
    phone_number: str | None = None
    phone_e164: str | None = None
    phone_verified: bool = False
    phone_verification_method: str | None = None
    display_name: str | None = None
    preferred_locale: str | None = None
    role: str
    is_active: bool
    is_verified: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AuthMeResponse(BaseModel):
    user: UserRead
    business_ids: list[str]
