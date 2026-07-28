FROM python:3.10-slim

WORKDIR /app

# Installer les dépendances
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN pip install scikit-learn Flask flask-cors joblib

# Copier le code
COPY . .

# Exposer le port de l'API
EXPOSE 5000

# Démarrer l'API par défaut
CMD ["python", "api/sentiment_api.py"]
