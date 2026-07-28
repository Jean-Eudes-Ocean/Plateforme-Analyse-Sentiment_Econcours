#!/usr/bin/env pwsh
# ==============================================================================
# push_to_github.ps1
# Script PowerShell pour initialiser Git et pousser le projet sur GitHub
#
# UTILISATION :
#   1. Ouvrir PowerShell dans le dossier du projet
#   2. Verifier la variable $GITHUB_USERNAME ci-dessous
#   3. Executer : .\push_to_github.ps1
# ==============================================================================

# -- CONFIGURATION - MODIFIEZ CES VALEURS -------------------------------------
$GITHUB_USERNAME = "Jean-Eudes-Ocean"   # <-- Remplacez ici
$REPO_NAME       = "Plateforme-Analyse-Sentiment_Econcours"
$BRANCH          = "main"
# -----------------------------------------------------------------------------

$REPO_URL = "https://github.com/$GITHUB_USERNAME/$REPO_NAME.git"
$PROJECT_PATH = "c:\Users\roile\.gemini\antigravity-ide\scratch\Plateforme-Analyse-Sentiment"

Write-Host ""
Write-Host "=======================================================" -ForegroundColor Cyan
Write-Host "  Push vers GitHub : $REPO_URL" -ForegroundColor Cyan
Write-Host "=======================================================" -ForegroundColor Cyan
Write-Host ""

# Aller dans le dossier du projet
Set-Location $PROJECT_PATH

# Verifier que git est installe
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    Write-Host "[ERREUR] Git n'est pas installe ou pas dans le PATH." -ForegroundColor Red
    Write-Host "   Telechargez-le sur : https://git-scm.com/downloads" -ForegroundColor Yellow
    exit 1
}

Write-Host "[OK] Git trouve : $(git --version)" -ForegroundColor Green

# Initialiser Git si pas encore fait
if (-not (Test-Path ".git")) {
    Write-Host ""
    Write-Host "[INFO] Initialisation du depot Git local..." -ForegroundColor Yellow
    git init
    git checkout -b $BRANCH
    Write-Host "[OK] Depot initialise" -ForegroundColor Green
} else {
    Write-Host "[OK] Depot Git deja initialise" -ForegroundColor Green
}

# Configurer l'identite Git (si pas encore configure)
$gitName = git config --global user.name 2>$null
$gitEmail = git config --global user.email 2>$null

if (-not $gitName) {
    $inputName = Read-Host "Votre nom complet pour Git (ex: Jean Dupont)"
    git config --global user.name "$inputName"
}
if (-not $gitEmail) {
    $inputEmail = Read-Host "Votre email GitHub"
    git config --global user.email "$inputEmail"
}

Write-Host ""
Write-Host "[INFO] Configuration Git :" -ForegroundColor Yellow
Write-Host "   Nom   : $(git config --global user.name)" -ForegroundColor White
Write-Host "   Email : $(git config --global user.email)" -ForegroundColor White

# Ajouter le remote origin (ou le mettre a jour)
$existingRemote = git remote get-url origin 2>$null
if ($existingRemote) {
    Write-Host ""
    Write-Host "[INFO] Mise a jour du remote origin..." -ForegroundColor Yellow
    git remote set-url origin $REPO_URL
} else {
    Write-Host ""
    Write-Host "[INFO] Ajout du remote origin..." -ForegroundColor Yellow
    git remote add origin $REPO_URL
}
Write-Host "[OK] Remote : $REPO_URL" -ForegroundColor Green

# Ajouter tous les fichiers
Write-Host ""
Write-Host "[INFO] Ajout des fichiers au staging..." -ForegroundColor Yellow
git add .

# Verifier s'il y a des changements a committer
$status = git status --porcelain
if ($status) {
    Write-Host ""
    Write-Host "[INFO] Creation du commit initial..." -ForegroundColor Yellow
    git commit -m "feat: ajout initial du projet Plateforme Analyse Sentiment

- Frontend Angular 22 (Dashboard Decideur + Dashboard Admin)
- Backend Spring Boot 3 / Java 21 (API REST + JWT)
- Module Python / Flask (NLP LinearSVC + Scraping Apify)
- Configuration Docker Compose complete
- README detaille avec guide d'installation complet"
    Write-Host "[OK] Commit cree" -ForegroundColor Green
} else {
    Write-Host "[INFO] Rien a committer (working tree clean)" -ForegroundColor Cyan
}

# Pousser vers GitHub
Write-Host ""
Write-Host "[INFO] Push vers GitHub..." -ForegroundColor Yellow
Write-Host "   (GitHub vous demandera votre nom d'utilisateur et un Personal Access Token)" -ForegroundColor Gray
Write-Host ""

git push -u origin $BRANCH

if ($LASTEXITCODE -eq 0) {
    Write-Host ""
    Write-Host "=======================================================" -ForegroundColor Green
    Write-Host "  [SUCCES] Projet pousse avec succes sur GitHub !" -ForegroundColor Green
    Write-Host "  URL: https://github.com/$GITHUB_USERNAME/$REPO_NAME" -ForegroundColor Cyan
    Write-Host "=======================================================" -ForegroundColor Green
} else {
    Write-Host ""
    Write-Host "=======================================================" -ForegroundColor Red
    Write-Host "  [ERREUR] Erreur lors du push." -ForegroundColor Red
    Write-Host "  Verifiez que :" -ForegroundColor Yellow
    Write-Host "  1. Le depot '$REPO_NAME' existe sur github.com/$GITHUB_USERNAME" -ForegroundColor Yellow
    Write-Host "  2. Vous utilisez un Personal Access Token (pas votre mot de passe)" -ForegroundColor Yellow
    Write-Host "     -> https://github.com/settings/tokens/new" -ForegroundColor Yellow
    Write-Host "     -> Cochez 'repo' et generez le token" -ForegroundColor Yellow
    Write-Host "=======================================================" -ForegroundColor Red
}
