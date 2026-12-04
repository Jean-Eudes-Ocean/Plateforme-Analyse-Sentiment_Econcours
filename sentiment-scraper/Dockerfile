FROM python:3.10-slim

WORKDIR /app

# Installer PyTorch (version CPU légère pour conteneur) avant requirements.txt pour préserver le cache Docker
RUN pip install --no-cache-dir --default-timeout=300 torch --extra-index-url https://download.pytorch.org/whl/cpu
COPY requirements.txt .
RUN pip install --no-cache-dir --default-timeout=300 -r requirements.txt

# Copier le code
COPY . .

# Exposer le port de l'API
EXPOSE 5000

# Démarrer l'API par défaut
CMD ["python", "api/sentiment_api.py"]
