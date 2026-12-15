# Instalación de Orión PIO en una Mac

Guía para tener el servidor completo en tu Mac, sin servicios de pago.
Probada con macOS y Homebrew; los comandos van en la app Terminal.

## 1. Herramientas

```bash
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"   # si no tienes Homebrew
brew install python@3.12 git libpq
echo 'export PATH="$(brew --prefix libpq)/bin:$PATH"' >> ~/.zshrc && source ~/.zshrc
```

## 2. Código

```bash
mkdir -p ~/Orion && cd ~/Orion
git clone https://github.com/bryanlopezgonzalez80-beep/orion-pio-research-agent.git servidor
cd servidor
python3.12 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
```

## 3. Comprobar que todo funciona

```bash
.venv/bin/python -m compileall -q .
PYTHONPATH=. .venv/bin/python -m pytest -q -m "not network and not postgres"
```

Resultado esperado: todas las pruebas pasan (`passed`, sin `failed`).

## 4. Usarlo sin nube (SQLite)

Sin `DATABASE_URL`, Orión usa SQLite. Para no tocar la base del repositorio, usa una copia:

```bash
mkdir -p ~/Orion/datos
cp pio_dashboard.db ~/Orion/datos/orion.db
export PIO_DB_PATH=~/Orion/datos/orion.db
.venv/bin/python -m streamlit run app.py          # panel en http://localhost:8501
.venv/bin/python -m uvicorn orion_api.main:app    # API en http://127.0.0.1:8000/health
```

## 5. Usarlo contra PostgreSQL

```bash
read -rs DATABASE_URL && export DATABASE_URL       # pega la URL; no se muestra
PYTHONPATH=. .venv/bin/python scripts/db_status.py # estado sin datos sensibles
unset DATABASE_URL                                  # al terminar
```

Nunca escribas la URL completa en un chat, un correo ni un archivo del repositorio.

## 6. Variables de entorno

La lista completa, con su uso, está en `.env.example`. Ninguna es obligatoria en
desarrollo. En producción (`ORION_ENV=production`) son obligatorias
`ORION_API_KEY` (32 caracteres o más) y `ORION_ALLOWED_ORIGINS`.
`OPENAI_API_KEY` es opcional y es la única que genera costos.

## 7. Respaldos

Ver `docs/RECUPERACION.md`.
