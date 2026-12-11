FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# OCR local des images/PDF scannés envoyés sur WhatsApp (document_extraction) :
# tesseract (fra+eng) et pdftoppm (poppler) restent dans l'image, aucun envoi
# des documents à un tiers.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-fra poppler-utils \
    && rm -rf /var/lib/apt/lists/*

COPY . .

# Le service n'a besoin d'aucun privilège root : un utilisateur dédié limite
# l'impact d'une faille applicative (lecture/écriture hors du dossier app).
RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /app/data \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

# FORWARDED_ALLOW_IPS doit rester restreint lorsque le conteneur est joignable
# directement. Derrière un proxy géré (Render), le définir explicitement à la
# valeur fournie par l'hébergeur ("*" uniquement si le port est privé).
#
# La migration est appliquée ici avant Uvicorn : le plan gratuit Render
# n'exécute pas preDeployCommand. `scripts.migrate` est idempotent et ne fait
# qu'un `upgrade head`; avec une seule instance, il n'y a pas de course.
CMD ["sh", "-c", "python -m scripts.migrate && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips=${FORWARDED_ALLOW_IPS:-127.0.0.1}"]
