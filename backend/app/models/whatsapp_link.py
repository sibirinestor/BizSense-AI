"""Compatibility re-export.

The canonical ``WhatsAppLinkCode`` model lives in ``app.models.merchant`` in
this branch.  Keeping this module as a re-export lets the WhatsApp integration
tests and external imports use the feature branch path without registering the
same table twice in SQLAlchemy.
"""

from app.models.merchant import WhatsAppLinkCode

__all__ = ["WhatsAppLinkCode"]
