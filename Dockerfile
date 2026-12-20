# Oltalama URL tespit servisi + web paneli (GPU'suz sunucu için).
# Hugging Face Spaces (Docker SDK) ile uyumludur: 7860 kapısı, kök olmayan kullanıcı (uid 1000).
FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/* \
    && useradd -m -u 1000 user
USER user
WORKDIR /home/user/app
ENV PATH=/home/user/.local/bin:$PATH \
    PYTHONUNBUFFERED=1 PYTHONIOENCODING=utf-8 \
    HF_HOME=/home/user/app/.cache/hf

COPY --chown=user requirements-serve.txt .
RUN pip install --no-cache-dir --user torch==2.6.0 --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir --user -r requirements-serve.txt

# Dil modeli imaja gömülür; çalışma anında dışarıya istek atılmaz.
RUN python -c "from transformers import AutoModelForCausalLM, AutoTokenizer; n='Qwen/Qwen2.5-0.5B-Instruct'; AutoTokenizer.from_pretrained(n); AutoModelForCausalLM.from_pretrained(n)"

COPY --chown=user phishdet ./phishdet
COPY --chown=user service ./service
COPY --chown=user models ./models
COPY --chown=user results ./results
COPY --chown=user data/processed ./data/processed
COPY --chown=user reports/figures ./reports/figures

# Canlı ayarlar: GPU olmadığı için kademeli yapı (LLM yalnızca kararsız adreslerde çağrılır).
ENV HF_HUB_OFFLINE=1 \
    PHISHDET_MODEL_DIR=/home/user/app/models/1.0.0+veri.2026-12-19 \
    PHISHDET_PUBLIC=1 PHISHDET_SYSTEM=cascade PHISHDET_DEVICE=cpu \
    PHISHDET_RATE_LIMIT=60 PHISHDET_BATCH_MAX=50 PHISHDET_TRUST_PROXY=1

EXPOSE 7860
# --no-access-log: panelin ?url= bağlantıları erişim günlüğüne düşmesin (adresler kaydedilmez).
CMD ["python", "-m", "uvicorn", "service.app:app", "--host", "0.0.0.0", "--port", "7860", "--no-access-log"]
