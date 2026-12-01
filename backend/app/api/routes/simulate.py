from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.ai.sale_extraction import SaleExtractionProvider
from app.api.deps import (
    get_current_verified_user,
    get_db,
    get_financial_analysis_provider,
    get_messaging_provider,
    get_sale_extraction_provider,
    get_transcription_provider,
)
from app.core.config import get_settings
from app.services.financial_analysis_provider import FinancialAnalysisProvider
from app.messaging.base import MessagingProvider
from app.transcription.base import AudioTranscriptionProvider
from app.models.merchant import User
from app.schemas.conversation import ConversationRead, MessageRead, SimulatedInboundMessage, SimulationResponse
from app.services.conversation_service import SIMULATED_PHONE_NUMBER_ID
from app.services.message_processor import process_inbound_message

router = APIRouter(prefix="/api/simulate", tags=["simulation"])


@router.post("/whatsapp", response_model=SimulationResponse)
async def simulate_whatsapp_message(
    payload: SimulatedInboundMessage,
    db: Session = Depends(get_db),
    provider: MessagingProvider = Depends(get_messaging_provider),
    transcription_provider: AudioTranscriptionProvider | None = Depends(get_transcription_provider),
    sale_extraction_provider: SaleExtractionProvider | None = Depends(get_sale_extraction_provider),
    financial_analysis_provider: FinancialAnalysisProvider | None = Depends(
        get_financial_analysis_provider
    ),
    current_user: User = Depends(get_current_verified_user),
) -> SimulationResponse:
    # Le simulateur ne doit jamais utiliser le canal WhatsApp réel : sinon un
    # marchand authentifié pourrait faire envoyer de vrais messages à des
    # numéros arbitraires depuis le numéro Business. La décision dépend de la
    # configuration du déploiement (WHATSAPP_PROVIDER), pas du provider injecté,
    # afin qu'aucune surcharge de dépendance ne puisse rouvrir la route.
    provider_name = (get_settings().whatsapp_provider or "").strip().lower()
    if provider_name != "simulated":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Not found",
        )

    result = await process_inbound_message(
        db,
        provider=provider,
        # Isole le simulateur : le numéro saisi n'est pas vérifié et ne doit
        # jamais capter les messages WhatsApp réels de son propriétaire.
        payload=payload.model_copy(update={"phone_number_id": SIMULATED_PHONE_NUMBER_ID}),
        channel="whatsapp_simulated",
        authenticated_user=current_user,
        transcription_provider=transcription_provider,
        sale_extraction_provider=sale_extraction_provider,
        financial_analysis_provider=financial_analysis_provider,
    )
    return SimulationResponse(
        conversation=ConversationRead.model_validate(result.conversation),
        inbound_message=MessageRead.model_validate(result.inbound_message),
        outbound_messages=[MessageRead.model_validate(m) for m in result.outbound_messages],
        state=result.conversation.state,
    )
